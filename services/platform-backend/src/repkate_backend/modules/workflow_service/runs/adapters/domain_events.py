"""DomainEventPublisherPort adapter → workflow_event_service. Translates the execution module's kwargs seam into a ``WorkflowDomainEvent`` and"""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_service.events.protocol import (
    WorkflowDomainEvent,
)
from repkate_backend.modules.workflow_service.events.service import (
    WorkflowEventService,
)

from ..ports import RunEventReceipt


class DomainEventPublisherAdapter:
    def __init__(self, events: WorkflowEventService) -> None:
        self._events = events

    async def publish_run_event(
        self,
        *,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str | None,
        run_id: str,
        step_id: str | None,
        event_type: str,
        actor_user_id: str | None,
        origin_session_id: str | None,
        message: str | None,
        payload: dict[str, Any],
    ) -> RunEventReceipt:
        event = await self._events.publish(
            WorkflowDomainEvent(
                account_id=account_id,
                workflow_id=workflow_id,
                workflow_version_id=workflow_version_id,
                run_id=run_id,
                step_id=step_id,
                event_type=event_type,
                actor_user_id=actor_user_id,
                origin_session_id=origin_session_id,
                message=message,
                payload=payload,
            )
        )
        return RunEventReceipt(event_id=event.event_id, sequence=event.sequence)

    async def purge_run_events(self, run_id: str) -> int:
        return await self._events.purge_run_events(run_id)

    async def purge_superseded_activity(self) -> int:
        return await self._events.purge_superseded_activity()
