"""The publish stream, its compensation, and the pause flag.

Publish is an async generator, so these assert the FRAME SEQUENCE — that is the
API now, not a job row.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.user_service.dependencies import AuthClaims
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
        # The status column alone — pausing through `update_config` wrote an
        # empty draft, and resuming promoted it over the live version.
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
            missing=[Requirement(type="provider", key=key, label=key) for key in self._missing],
        )


class _Scheduler:
    def __init__(self) -> None:
        self.activated: list[str] = []
        self.cancelled: list[str] = []

    async def activate(self, *, account_id, workflow_id, trigger, workflow_json):
        self.activated.append(workflow_id)

    async def cancel_schedules_for_workflow(self, *, account_id, workflow_id):
        self.cancelled.append(workflow_id)


def _service(
    *,
    workflows: _Workflows | None = None,
    readiness: _Readiness | None = None,
    scheduler: _Scheduler | None = None,
) -> tuple[WorkflowLifecycleService, _Workflows, _Scheduler]:
    workflows = workflows or _Workflows()
    scheduler = scheduler or _Scheduler()
    service = WorkflowLifecycleService(
        readiness=readiness or _Readiness(),  # type: ignore[arg-type]
        post_provision=PostProvision({"scheduler": scheduler}),  # type: ignore[arg-type]
        workflows=workflows,  # type: ignore[arg-type]
    )
    return service, workflows, scheduler


async def _frames(service: WorkflowLifecycleService, workflow_id: str = "wf_1") -> list:
    return [frame async for frame in service.publish(workflow_id, caller=_CALLER)]


@pytest.mark.asyncio
async def test_publish_streams_each_step_then_completes() -> None:
    service, workflows, _ = _service()

    frames = await _frames(service)

    assert [f.type for f in frames] == ["started", "step", "step", "completed"]
    assert [f.step.value for f in frames if f.step] == ["validating", "promoting"]
    assert workflows.updates[-1]["status"] == "active"


@pytest.mark.asyncio
async def test_scheduling_step_only_appears_when_a_trigger_is_declared() -> None:
    doc = dict(_DOC)
    doc["scheduler"] = {"cron_expression": "0 7 * * *", "timezone": "Asia/Kolkata"}
    service, _workflows, scheduler = _service(workflows=_Workflows(doc))

    frames = await _frames(service)

    assert "scheduling" in [f.step.value for f in frames if f.step]
    assert scheduler.activated == ["wf_1"]


@pytest.mark.asyncio
async def test_not_ready_fails_on_the_first_step_and_names_the_blockers() -> None:
    """The whole point of streaming: the caller learns WHY immediately, and nothing
    downstream of validation ran."""
    service, workflows, scheduler = _service(
        readiness=_Readiness(ready=False, missing=["connector_ref:slack"])
    )

    frames = await _frames(service)

    assert frames[-1].type == "failed"
    assert frames[-1].data["blockers"] == ["connector_ref:slack"]
    assert scheduler.activated == []
    assert workflows.updates == []


@pytest.mark.asyncio
async def test_promote_failure_tears_down_what_this_publish_created() -> None:
    """Compensation is scoped to this run: the trigger it just registered is
    cancelled."""
    doc = dict(_DOC)
    doc["scheduler"] = {"cron_expression": "0 7 * * *", "timezone": "UTC"}

    class _FailingPromote(_Workflows):
        async def update_config(self, *, account_id, workflow_id, config, status=None):
            raise RuntimeError("db down")

    service, _workflows, scheduler = _service(workflows=_FailingPromote(doc))

    frames = await _frames(service)

    assert frames[-1].type == "failed"
    assert scheduler.cancelled == ["wf_1"]


@pytest.mark.asyncio
async def test_missing_workflow_fails_without_touching_anything() -> None:
    workflows = _Workflows()
    workflows.doc = None  # type: ignore[assignment]
    service, _w, scheduler = _service(workflows=workflows)

    frames = await _frames(service)

    assert frames[-1].type == "failed"
    assert scheduler.activated == []


@pytest.mark.asyncio
async def test_pause_is_only_a_status_flag() -> None:
    """No teardown: resuming costs nothing."""
    service, workflows, scheduler = _service()

    await service.pause("wf_1", caller=_CALLER)

    assert workflows.updates == [{"workflow_id": "wf_1", "status": "paused"}]
    assert scheduler.cancelled == []


@pytest.mark.asyncio
async def test_delete_tears_down_then_archives() -> None:
    service, workflows, scheduler = _service()

    await service.delete("wf_1", caller=_CALLER)

    assert scheduler.cancelled == ["wf_1"]
    assert workflows.archived == ["wf_1"]
