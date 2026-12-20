"""Ports owned by the triggering concern: how a workflow starts running. `SchedulerPort` is the first, concrete one (moved here from `orchestration/ports.py`"""

from __future__ import annotations

from typing import Any, Protocol


class SchedulerPort(Protocol):
    async def create_schedule(
        self,
        *,
        account_id: str,
        workflow_id: str,
        cron_expression: str,
        timezone: str,
        input_json: dict[str, Any] | None = None,
    ) -> None: ...

    async def cancel_schedules_for_workflow(
        self,
        *,
        account_id: str,
        workflow_id: str,
    ) -> None: ...


class TriggerActivator(Protocol):
    """Owns one trigger type's lifecycle: turning a declared `WorkflowDocument` field
    into a live activation (and tearing it down again). `SchedulerActivator` is the
    only implementation today; a second (`message_trigger`, `webhook_trigger`, ...)
    is additive — a new activator + one `triggering.registry` entry, no change to
    the node that drives them.
    """

    #: The `WorkflowDocument` field this activates, e.g. "scheduler".
    field: str
    #: `trigger.*` data paths this makes available at run time (for the
    #: data-availability preflight check on `when` references — not yet built).
    produces: tuple[str, ...]

    async def activate(
        self,
        *,
        account_id: str,
        workflow_id: str,
        trigger: Any,
        workflow_json: Any,
    ) -> None: ...

    async def deactivate(self, *, account_id: str, workflow_id: str) -> None: ...
