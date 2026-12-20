"""End-to-end through the real HTTP layer: router → WorkflowLifecycleService →
SSE bytes → parsed frames. Unlike test_workflow_lifecycle_service.py (which calls
the service directly), this catches wiring bugs a unit test can't: the route
decorator, the SSE encoding, the dependency lookup off `app.state`.

Same fake-collaborator style as test_billing_service.py's router tests — a bare
FastAPI app, the real router mounted, fakes on `app.state`, auth overridden.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from repkate_backend.modules.user_service.dependencies import AuthClaims, get_current_user
from repkate_backend.modules.workflow_service.definition.router import router
from repkate_backend.modules.workflow_service.orchestration.activation import PostProvision
from repkate_backend.modules.workflow_service.orchestration.readiness_types import (
    ReadinessResult,
    Requirement,
)
from repkate_backend.modules.workflow_service.orchestration.service import (
    WorkflowLifecycleService,
)

_CALLER = AuthClaims(user_id="usr_1", account_id="acct_1")

_DOC: dict[str, Any] = {
    "schemaVersion": "workflow.v1",
    "workflowId": "wf_1",
    "version": "1.0.0",
    "name": "Daily digest",
    "steps": [{"id": "s", "kind": "human", "substeps": [{"id": "s", "type": "human.approval"}]}],
}


class _Workflows:
    def __init__(self, doc: dict[str, Any] | None = None) -> None:
        self.doc = doc if doc is not None else dict(_DOC)
        self.updates: list[dict[str, Any]] = []
        self.archived: list[str] = []

    async def get_workflow(self, workflow_id, account_id, *, caller):
        if self.doc is None:
            return None
        return {"workflowJson": self.doc, "draftVersionId": "wfv_2"}

    async def update_config(self, *, account_id, workflow_id, config, status=None):
        self.updates.append({"workflow_id": workflow_id, "status": status})
        return None

    async def set_status(self, *, account_id, workflow_id, status):
        # Pause/resume write the status COLUMN and nothing else. Going through
        # `update_config` wrote an empty draft version and resuming promoted it
        # over the live one, which is why they no longer share a path.
        self.updates.append({"workflow_id": workflow_id, "status": status})
        return None

    async def archive(self, *, account_id, workflow_id, caller):
        self.archived.append(workflow_id)


class _Readiness:
    def __init__(self, *, ready: bool = True, missing: list[str] | None = None) -> None:
        self._ready = ready
        self._missing = missing or []

    async def validate(self, workflow_json, account_id, workflow_id=None, available=None):
        return ReadinessResult(
            ready=self._ready,
            missing=[Requirement(type="provider", key=k, label=k) for k in self._missing],
        )


def _app(
    *, workflows: _Workflows | None = None, readiness: _Readiness | None = None,
) -> tuple[FastAPI, _Workflows]:
    workflows = workflows or _Workflows()
    lifecycle = WorkflowLifecycleService(
        readiness=readiness or _Readiness(),  # type: ignore[arg-type]
        post_provision=PostProvision({}),
        workflows=workflows,  # type: ignore[arg-type]
    )
    app = FastAPI()
    app.include_router(router)
    app.state._workflow_lifecycle_service = lifecycle
    app.state._workflow_readiness_service = readiness or _Readiness()
    app.state._workflow_api_service = None  # unused by the endpoints under test
    app.dependency_overrides[get_current_user] = lambda: _CALLER
    return app, workflows


def _parse_sse(body: str) -> list[dict[str, Any]]:
    frames = []
    for line in body.split("\n"):
        if line.startswith("data: "):
            frames.append(json.loads(line[len("data: "):])["value"])
    return frames


def test_deploy_streams_over_real_http_and_completes() -> None:
    """The full path: POST → router → service.publish (async generator) → SSE
    bytes → parsed frames. Proves the route is wired, not just the service."""
    app, workflows = _app()

    with TestClient(app) as client:
        response = client.post("/api/v1/workflow-orchestration/workflows/wf_1/deploy")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = _parse_sse(response.text)
    assert [f["type"] for f in frames] == ["started", "step", "step", "completed"]
    assert workflows.updates[-1]["status"] == "active"


def test_deploy_not_ready_streams_a_failed_frame_not_a_500() -> None:
    app, workflows = _app(readiness=_Readiness(ready=False, missing=["slack"]))

    with TestClient(app) as client:
        response = client.post("/api/v1/workflow-orchestration/workflows/wf_1/deploy")

    assert response.status_code == 200
    frames = _parse_sse(response.text)
    assert frames[-1]["type"] == "failed"
    assert frames[-1]["blockers"] == ["slack"]
    assert workflows.updates == []


@pytest.mark.parametrize("action,expected_status", [("pause", "paused"), ("resume", "active")])
def test_pause_and_resume_are_plain_status_updates(action: str, expected_status: str) -> None:
    app, workflows = _app()

    with TestClient(app) as client:
        response = client.post(f"/api/v1/workflow-orchestration/workflows/wf_1/{action}")

    assert response.status_code == 204
    assert workflows.updates == [{"workflow_id": "wf_1", "status": expected_status}]


def test_delete_tears_down_over_real_http() -> None:
    app, workflows = _app()

    with TestClient(app) as client:
        response = client.delete("/api/v1/workflow-orchestration/workflows/wf_1")

    assert response.status_code == 204
    assert workflows.archived == ["wf_1"]
