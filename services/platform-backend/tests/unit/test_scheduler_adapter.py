"""SchedulerActivator: idempotent ensure (no duplicate crons on re-run) + optional no-op.

ActivateTriggersNode reaches the standalone scheduler service only through this
activator (behind SchedulerPort) — the same port/adapter shape as runtime
provisioning. Also covers the TriggerActivator surface (activate/deactivate).
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.triggering.scheduler_activator import (
    SchedulerActivator,
)


@pytest.fixture
def _stub_schedule_create(monkeypatch: pytest.MonkeyPatch) -> type:
    """The real scheduler_service package can't import in tests (pre-existing
    archived-chain break: scheduler_router imports workflow_metadata_service), so
    stub ``ScheduleCreate`` in sys.modules to exercise the adapter logic in isolation."""

    class ScheduleCreate:
        def __init__(self, **kw: Any) -> None:
            self.__dict__.update(kw)

    pkg_name = "repkate_backend.modules.scheduler_service"
    schemas_name = f"{pkg_name}.scheduler_schemas"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = []
    schemas = types.ModuleType(schemas_name)
    schemas.ScheduleCreate = ScheduleCreate  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, pkg_name, pkg)
    monkeypatch.setitem(sys.modules, schemas_name, schemas)
    return ScheduleCreate


class FakeSchedulerService:
    """Stands in for app.state._scheduler_service (the standalone module)."""

    def __init__(self, existing: list[Any] | None = None) -> None:
        self.schedules = list(existing or [])
        self.created: list[Any] = []
        self.canceled: list[str] = []

    async def list_schedules(
        self, account_id: str, *, status: Any = None, limit: int = 200, offset: int = 0
    ) -> list[Any]:
        _ = account_id, status, limit, offset
        return self.schedules

    async def cancel_schedule(self, schedule_id: str, account_id: str) -> None:
        _ = account_id
        self.canceled.append(schedule_id)

    async def create_schedule(self, account_id: str, request: Any) -> None:
        _ = account_id
        self.created.append(request)


def _sched(id: str, workflow_id: str, status: str = "active") -> SimpleNamespace:
    return SimpleNamespace(id=id, workflow_id=workflow_id, status=status)


@pytest.mark.asyncio
async def test_create_cancels_existing_active_then_creates(_stub_schedule_create: type) -> None:
    """Idempotent ensure: a re-run cancels the workflow's existing active schedule
    before creating, so crons don't stack."""
    svc = FakeSchedulerService(existing=[_sched("sch_old", "wf_1", status="active")])
    adapter = SchedulerActivator(svc)

    await adapter.create_schedule(
        account_id="acct_1", workflow_id="wf_1", cron_expression="0 9 * * *", timezone="UTC"
    )

    assert svc.canceled == ["sch_old"]  # old one canceled first
    assert len(svc.created) == 1
    assert svc.created[0].cron_expression == "0 9 * * *"


@pytest.mark.asyncio
async def test_create_leaves_other_workflows_and_canceled_alone(
    _stub_schedule_create: type,
) -> None:
    svc = FakeSchedulerService(
        existing=[
            _sched("sch_other", "wf_2", status="active"),  # different workflow
            _sched("sch_dead", "wf_1", status="canceled"),  # already canceled
        ]
    )
    adapter = SchedulerActivator(svc)

    await adapter.create_schedule(
        account_id="acct_1", workflow_id="wf_1", cron_expression="* * * * *", timezone="UTC"
    )

    assert svc.canceled == []  # nothing active for wf_1 to cancel
    assert len(svc.created) == 1


@pytest.mark.asyncio
async def test_create_with_no_existing_just_creates(_stub_schedule_create: type) -> None:
    svc = FakeSchedulerService()
    adapter = SchedulerActivator(svc)

    await adapter.create_schedule(
        account_id="acct_1", workflow_id="wf_1", cron_expression="* * * * *", timezone="UTC"
    )

    assert svc.canceled == []
    assert len(svc.created) == 1


@pytest.mark.asyncio
async def test_no_service_is_noop() -> None:
    adapter = SchedulerActivator(None)
    # must not raise
    await adapter.create_schedule(
        account_id="a", workflow_id="w", cron_expression="* * * * *", timezone="UTC"
    )
    await adapter.cancel_schedules_for_workflow(account_id="a", workflow_id="w")


@pytest.mark.asyncio
async def test_cancel_for_workflow_cancels_only_active_of_that_workflow() -> None:
    svc = FakeSchedulerService(
        existing=[
            _sched("sch_a", "wf_1", status="active"),
            _sched("sch_b", "wf_1", status="canceled"),
            _sched("sch_c", "wf_2", status="active"),
        ]
    )
    adapter = SchedulerActivator(svc)

    await adapter.cancel_schedules_for_workflow(account_id="acct_1", workflow_id="wf_1")

    assert svc.canceled == ["sch_a"]


@pytest.mark.asyncio
async def test_activate_maps_the_trigger_onto_ensure_semantics(
    _stub_schedule_create: type,
) -> None:
    """`ActivateTriggersNode` calls `activate`, not `create_schedule` — that
    indirection is what keeps the node generic over trigger types. It must still
    land on the same ensure-one-active-schedule behavior."""
    svc = FakeSchedulerService(existing=[_sched("sch_old", "wf_1", status="active")])
    activator = SchedulerActivator(svc)
    trigger = SimpleNamespace(cron_expression="0 9 * * 1-5", timezone="Asia/Kolkata")
    workflow_json = SimpleNamespace(
        resolved_scheduler_input_json=lambda: {"notify": "+91"},
    )

    await activator.activate(
        account_id="acct_1", workflow_id="wf_1",
        trigger=trigger, workflow_json=workflow_json,
    )

    assert svc.canceled == ["sch_old"], "activate must still cancel the prior schedule"
    assert len(svc.created) == 1
    created = svc.created[0]
    assert created.cron_expression == "0 9 * * 1-5"
    assert created.timezone == "Asia/Kolkata"
    assert created.input_json == {"notify": "+91"}


@pytest.mark.asyncio
async def test_deactivate_cancels_the_workflows_schedules() -> None:
    svc = FakeSchedulerService(existing=[_sched("sch_a", "wf_1", status="active")])

    await SchedulerActivator(svc).deactivate(account_id="acct_1", workflow_id="wf_1")

    assert svc.canceled == ["sch_a"]


def test_scheduler_activator_is_registered_for_its_workflow_json_field() -> None:
    """The registry is what makes `ActivateTriggersNode` generic; a trigger whose
    field isn't registered is silently never activated, so pin the wiring."""
    from repkate_backend.modules.workflow_service.triggering import TRIGGER_ACTIVATORS

    assert TRIGGER_ACTIVATORS[SchedulerActivator.field] == "scheduler"
