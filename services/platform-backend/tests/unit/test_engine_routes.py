"""The two routes the execution engine calls, through the real HTTP layer.

Both are mounted at /internal (not /api/internal) so the gateway's /api/* proxy
rule cannot reach them, and both resolve the account from the run or workflow —
the engine sends identifiers only.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from repkate_backend.core.config import get_settings
from repkate_backend.modules.workflow_service.interactions.engine_router import engine_router
from repkate_backend.modules.workflow_service.interactions.user_interaction_router import (
    require_runtime_access,
)
from repkate_backend.modules.workflow_service.runs.plan_router import plan_router

_WORKFLOW = {
    # Required on every stored document, and what `migrate` dispatches on.
    "schemaVersion": "workflow.v1",
    "workflowId": "gmail_to_slack",
    "steps": [
        {"id": "read", "capabilityRef": "connector.gmail.gmail_search_mail", "provider": "gmail",
         "input": {"query": "inbox"}},
        {"id": "branch", "capabilityRef": "logic.condition.evaluate",
         "input": {"left": "a", "operator": "equals", "right": "a"}},
        {"id": "hold", "capabilityRef": "human.gate.approve", "input": {"title": "Send?"}},
        {"id": "pause", "capabilityRef": "logic.timer.wait", "input": {"seconds": 60}},
    ],
}


class _Workflows:
    async def account_of(self, workflow_id: str) -> str | None:
        return "acct_1" if workflow_id == "wf_1" else None


class _Versions:
    async def get_version(self, workflow_id: str, version_id: str, account_id: str) -> Any:
        if version_id != "wfv_1":
            return None
        return type("V", (), {"workflow_json": _WORKFLOW})()


class _Connections:
    async def connection_ids(self, account_id: str) -> dict[str, str]:
        return {"gmail": "conn_gmail"}


class _Runs:
    def __init__(self) -> None:
        self.run = type("R", (), {
            "id": "run_1", "account_id": "acct_1",
            "workflow_id": "wf_1", "workflow_version_id": "wfv_1",
        })()

    async def get(self, run_id: str) -> Any:
        return self.run if run_id == "run_1" else None


class _Interactions:
    def __init__(self) -> None:
        self.created: list[Any] = []

    async def create_runtime_interaction(self, account_id: str, run_id: str, req: Any) -> Any:
        self.created.append((account_id, run_id, req))
        return type("I", (), {"id": "pa_1"})()


def _client() -> tuple[TestClient, _Interactions]:
    interactions = _Interactions()
    app = FastAPI()
    app.state._plan_workflow_owner = _Workflows()
    app.state._execution_workflow_read = _Versions()
    app.state._connection_service = _Connections()
    app.state._engine_run_lookup = _Runs()
    app.state._user_interaction_service = interactions
    app.include_router(plan_router)
    app.include_router(engine_router)
    # The shared service token is checked for real elsewhere; bypass it here so
    # these tests pin routing and payload shape, not auth.
    app.dependency_overrides[require_runtime_access] = lambda: None
    app.dependency_overrides[get_settings] = get_settings
    return TestClient(app), interactions


# ── GET /internal/workflows/{id}/versions/{vid}/plan ────────────────────────


def test_the_plan_is_what_planparser_requires() -> None:
    client, _ = _client()

    plan = client.get("/internal/workflows/wf_1/versions/wfv_1/plan").json()

    # PlanParser throws without schemaVersion and reads `versionId`, not `version`.
    assert plan["schemaVersion"] == "plan.v1"
    assert plan["versionId"] == "wfv_1"
    assert plan["strictTypes"] is True


def test_every_node_routes_to_the_executor_that_can_run_it() -> None:
    client, _ = _client()

    plan = client.get("/internal/workflows/wf_1/versions/wfv_1/plan").json()
    ops = {op["id"]: op for op in plan["ops"]}

    assert ops["read"]["executor"] == "connector"
    assert ops["branch"]["executor"] == "logic"
    assert ops["hold"]["executor"] == "human"
    # Shares the `logic` namespace but is a durable sleep, not a comparison.
    assert ops["pause"]["executor"] == "timer"


def test_the_plan_carries_a_connection_id_never_a_credential() -> None:
    client, _ = _client()

    plan = client.get("/internal/workflows/wf_1/versions/wfv_1/plan").json()
    ops = {op["id"]: op for op in plan["ops"]}

    assert ops["read"]["connectionId"] == "conn_gmail"
    # Nothing that stays inside the engine needs one.
    assert ops["branch"]["connectionId"] is None
    assert ops["hold"]["connectionId"] is None


@pytest.mark.parametrize(
    ("workflow_id", "version_id"), [("wf_missing", "wfv_1"), ("wf_1", "wfv_missing")]
)
def test_an_unknown_workflow_or_version_is_404_not_a_500(workflow_id: str, version_id: str) -> None:
    client, _ = _client()

    response = client.get(f"/internal/workflows/{workflow_id}/versions/{version_id}/plan")

    assert response.status_code == 404


# ── POST /internal/interactions ─────────────────────────────────────────────


def test_raising_a_gate_resolves_the_account_from_the_run() -> None:
    """The engine sends run + op only; everything else is looked up here."""
    client, interactions = _client()

    response = client.post(
        "/internal/interactions",
        json={
            "runId": "run_1",
            "opId": "hold",
            "prompt": {"title": "Approve?", "kind": "approval"},
        },
    )

    assert response.status_code == 200
    account_id, run_id, req = interactions.created[0]
    assert (account_id, run_id) == ("acct_1", "run_1")
    assert req.workflow_id == "wf_1"
    assert req.op_id == "hold"
    assert req.kind == "approval"
    assert req.prompt == "Approve?"
    # The structured payload survives for the UI to render a form from.
    assert req.context_json["title"] == "Approve?"


def test_the_gate_key_is_stable_so_a_retried_activity_does_not_raise_two() -> None:
    client, interactions = _client()

    for _ in range(2):
        client.post("/internal/interactions", json={"runId": "run_1", "opId": "hold", "prompt": {}})

    keys = {req.interaction_key for _, _, req in interactions.created}
    assert keys == {"gate:run_1:hold"}


def test_a_gate_without_a_kind_defaults_to_collecting_input() -> None:
    client, interactions = _client()

    client.post("/internal/interactions", json={"runId": "run_1", "opId": "ask", "prompt": {}})

    assert interactions.created[0][2].kind == "runtime_user_input"


def test_a_gate_for_an_unknown_run_is_refused() -> None:
    client, _ = _client()

    response = client.post(
        "/internal/interactions", json={"runId": "run_missing", "opId": "hold", "prompt": {}}
    )

    assert response.status_code == 404
