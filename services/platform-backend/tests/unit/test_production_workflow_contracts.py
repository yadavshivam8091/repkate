"""Production-boundary contracts for authoring, deployment, and dispatch.

These tests intentionally compose real backend services at their public ports.
They avoid external LLMs, Docker, and Redis while asserting the payloads those
systems receive. Live infrastructure checks live in the operations runbook.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.entry import CapabilityCatalogEntry
from repkate_backend.modules.workflow_service.catalog.service import CapabilityCatalogService
from repkate_backend.modules.workflow_service.runs.executor.temporal import (
    TemporalExecutor,
    run_workflow_id,
)
from repkate_backend.modules.workflow_service.runs.ports import RunSpec, runtime_outputs_to_refs


def _entry(
    *,
    provider: str,
    action: str,
    input_schema: dict[str, Any],
    output_schema: dict[str, Any],
    version: str = "1",
) -> CapabilityCatalogEntry:
    return CapabilityCatalogEntry(
        capability_ref=f"connector.{provider}.{action}",
        version=version,
        provider=provider,
        action=action,
        type="action",
        category="connector",
        connection="credential",
        connection_spec={"kind": "api_key", "fields": {}},
        display_name=provider.title(),
        icon_url=None,
        description=f"{provider} {action}",
        tags=[provider, action],
        input_schema=input_schema,
        output_schema=output_schema,
        safety={"effect": "write" if action.startswith("send") else "read"},
        executor={
            "runner": "ActivepieceRunner",
            "provider": provider,
            "action": action,
            "input_map": {},
            "output_map": {},
        },
        is_default=True,
    )


class _CatalogRepository:
    def __init__(self, entries: list[CapabilityCatalogEntry]) -> None:
        self.entries = entries

    async def list_actions(
        self, *, enabled_only: bool = True, refs: set[str] | None = None
    ) -> list[CapabilityCatalogEntry]:
        del enabled_only
        return (
            self.entries
            if refs is None
            else [entry for entry in self.entries if entry.capability_ref in refs]
        )


def _catalog(entries: list[CapabilityCatalogEntry]) -> CapabilityCatalogService:
    return CapabilityCatalogService(_CatalogRepository(entries))  # type: ignore[arg-type]


def _workflow(*, second_message: object) -> dict[str, Any]:
    return {
        "schemaVersion": "workflow.v1",
        "workflowId": "wf_contract",
        "version": "1.0.0",
        "name": "Fetch and notify",
        "steps": [
            {
                "id": "fetch",
                "capabilityRef": "connector.reports.fetch",
                "category": "connector",
                "provider": "reports",
                "action": "fetch",
                "input": {},
            },
            {
                "id": "notify",
                "capabilityRef": "connector.slack.send_message",
                "category": "connector",
                "provider": "slack",
                "action": "send_message",
                "input": {"message": second_message},
            },
        ],
        "output": {"sent_at": "{{$.steps.notify.output.ts}}"},
    }


@pytest.mark.asyncio
async def test_deploy_accepts_a_typed_step_to_step_mapping() -> None:
    fetch = _entry(
        provider="reports",
        action="fetch",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        output_schema={
            "type": "object",
            "properties": {"summary": {"type": "string", "kind": "scalar"}},
            "additionalProperties": False,
        },
    )
    slack = _entry(
        provider="slack",
        action="send_message",
        input_schema={
            "type": "object",
            "properties": {"message": {"type": "string", "kind": "scalar"}},
            "required": ["message"],
            "additionalProperties": False,
        },
        output_schema={
            "type": "object",
            "properties": {"ts": {"type": "string", "kind": "scalar"}},
            "additionalProperties": False,
        },
    )

    result = await _catalog([fetch, slack]).deploy_check(
        _workflow(second_message="{{$.steps.fetch.output.summary}}"),
    )

    assert result.allowed is True


@pytest.mark.asyncio
async def test_deploy_blocks_incompatible_mapping_and_unknown_capability_ref() -> None:
    fetch = _entry(
        provider="reports",
        action="fetch",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        output_schema={
            "type": "object",
            "properties": {"total": {"type": "number", "kind": "scalar"}},
            "additionalProperties": False,
        },
    )
    slack = _entry(
        provider="slack",
        action="send_message",
        input_schema={
            "type": "object",
            "properties": {"message": {"type": "string", "kind": "scalar"}},
            "required": ["message"],
            "additionalProperties": False,
        },
        output_schema={
            "type": "object",
            "properties": {"ts": {"type": "string", "kind": "scalar"}},
            "additionalProperties": False,
        },
    )
    catalog = _catalog([fetch, slack])
    # Catalog that never has the "fetch" capability at all — models a workflow
    # whose pinned capability isn't in the catalog (removed or never imported).
    catalog_without_fetch = _catalog([slack])

    incompatible = await catalog.deploy_check(
        _workflow(second_message="{{$.steps.fetch.output.total}}"),
    )
    unknown_ref = await catalog_without_fetch.deploy_check(
        _workflow(second_message="Done"),
    )

    assert "type_mismatch" in {error.code for error in incompatible.errors}
    assert {error.code for error in unknown_ref.errors} == {"unknown_capability"}


class _Queue:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], str | None]] = []

    async def publish(
        self,
        channel: str,
        message: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> None:
        self.calls.append((channel, message, idempotency_key))


@pytest.mark.asyncio
async def test_the_engine_is_told_what_to_run_never_the_secrets() -> None:
    """The command handed to Temporal carries identifiers only.

    ``workflow_json`` holds credentials and step configuration; if it crossed
    this boundary it would be persisted verbatim in Temporal's workflow history,
    which is a different trust domain and is retained for days.
    """
    started: list[dict[str, Any]] = []
    emitted: list[dict[str, Any]] = []

    class _Handle:
        async def result(self) -> dict[str, Any]:
            return {"total": 42}

    class _Client:
        async def start_workflow(self, *args: Any, **kwargs: Any) -> _Handle:
            started.append({"args": args, "kwargs": kwargs})
            return _Handle()

    async def emit(frame: dict[str, Any]) -> None:
        emitted.append(frame)

    spec = RunSpec(
        run_id="run_1",
        account_id="acct_1",
        workflow_id="wf_1",
        workflow_version_id="wfv_1",
        workflow_json={"credential": "must-not-cross-the-engine-boundary"},
        inputs={"period": "2026-07"},
        runtime_id=None,
        runtime_endpoint=None,
        session_id="conv_1",
        ref_id="workflow_run:run_1",
    )
    executor = TemporalExecutor(
        target="unused", namespace="default", task_queue="workflow", client=_Client()
    )

    result = await executor.execute(spec, emit=emit)

    assert result.status == "completed"
    assert emitted[0]["type"] == "STEP_STARTED"
    # Both finish paths must persist outputs the same way; only `summary` would
    # leave the run's outputs list empty for every Temporal-executed run.
    assert result.summary == {"total": 42}
    assert result.outputs == runtime_outputs_to_refs("run_1", {"total": 42})

    call = started[0]
    assert call["args"][0] == "RunWorkflow"
    assert call["args"][1] == {
        "workflowId": "wf_1",
        "versionId": "wfv_1",
        # The engine calls back with this id (gates, sessions). Omitting it made the
        # engine send the Temporal workflow id, which no run row matches.
        "runId": "run_1",
        "inputs": {"period": "2026-07"},
        "caseKey": "workflow_run:run_1",
    }
    # Deduplication is Temporal's job, keyed on this id.
    assert call["kwargs"]["id"] == run_workflow_id(spec) == "run:wf_1:run_1"
    assert call["kwargs"]["task_queue"] == "workflow"
    assert "must-not-cross-the-engine-boundary" not in str(call)
