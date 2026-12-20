"""Scheduler trigger activator — ensure semantics: cancels existing before creating."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from repkate_backend.modules.scheduler_service.domain import (
        ScheduleCreate,
        ScheduleOut,
        ScheduleStatus,
    )
    from repkate_backend.modules.workflow_service.definition.schemas import (
        WorkflowDocument,
        WorkflowScheduler,
    )


class _SchedulerService(Protocol):
    """The subset of the scheduler service this adapter depends on."""

    async def create_schedule(self, account_id: str, request: ScheduleCreate) -> ScheduleOut: ...

    async def list_schedules(
        self,
        account_id: str,
        *,
        status: ScheduleStatus | None,
        limit: int,
        offset: int,
    ) -> list[ScheduleOut]: ...

    async def cancel_schedule(self, schedule_id: str, account_id: str) -> ScheduleOut: ...


class SchedulerActivator:
    #: The `WorkflowDocument` field this activates — see `triggering/ports.py`'s
    #: `TriggerActivator` and `triggering/registry.py`.
    field = "scheduler"
    produces: tuple[str, ...] = ("inputs",)

    def __init__(self, scheduler_service: _SchedulerService | None) -> None:
        self._scheduler = scheduler_service

    async def create_schedule(
        self,
        *,
        account_id: str,
        workflow_id: str,
        cron_expression: str,
        timezone: str,
        input_json: dict[str, Any] | None = None,
    ) -> None:
        if self._scheduler is None:
            return
        # Lazy: avoids a hard import-time dependency on scheduler_service from
        # this module's load path.
        from repkate_backend.modules.scheduler_service.domain import ScheduleCreate

        # ensure exactly one active schedule per workflow (idempotent on re-run).
        await self._cancel_active_for_workflow(account_id, workflow_id)
        await self._scheduler.create_schedule(
            account_id,
            ScheduleCreate(
                workflow_id=workflow_id,
                cron_expression=cron_expression,
                timezone=timezone,
                input_json=input_json,
            ),
        )

    async def cancel_schedules_for_workflow(
        self,
        *,
        account_id: str,
        workflow_id: str,
    ) -> None:
        if self._scheduler is None:
            return
        await self._cancel_active_for_workflow(account_id, workflow_id)

    async def _cancel_active_for_workflow(self, account_id: str, workflow_id: str) -> None:
        if self._scheduler is None:
            return
        schedules = await self._scheduler.list_schedules(
            account_id,
            status=None,
            limit=200,
            offset=0,
        )
        for schedule in schedules:
            if getattr(schedule, "workflow_id", None) != workflow_id:
                continue
            if getattr(schedule, "status", None) == "canceled":
                continue
            await self._scheduler.cancel_schedule(schedule.id, account_id)

    # -- TriggerActivator --------------------------------------------------

    async def activate(
        self,
        *,
        account_id: str,
        workflow_id: str,
        trigger: WorkflowScheduler,
        workflow_json: WorkflowDocument,
    ) -> None:
        await self.create_schedule(
            account_id=account_id,
            workflow_id=workflow_id,
            cron_expression=trigger.cron_expression,
            timezone=trigger.timezone,
            input_json=workflow_json.resolved_scheduler_input_json(),
        )

    async def deactivate(self, *, account_id: str, workflow_id: str) -> None:
        await self.cancel_schedules_for_workflow(account_id=account_id, workflow_id=workflow_id)
