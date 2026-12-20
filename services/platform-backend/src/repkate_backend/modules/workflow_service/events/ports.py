"""Ports for the workflow event service. ``WorkflowEventPublisherPort`` is THE producer seam: any module that needs to emit"""

from __future__ import annotations

from typing import Any, Protocol

from .protocol import WorkflowDomainEvent


class WorkflowEventPublisherPort(Protocol):
    """Persist a domain event (activity row) then best-effort live fanout."""

    async def publish(self, event: WorkflowDomainEvent) -> WorkflowDomainEvent: ...

    async def record_workflow_activity(
        self,
        *,
        account_id: str,
        workflow_id: str,
        event_type: str,
        workflow_version_id: str | None = ...,
        actor_user_id: str | None = ...,
        origin_session_id: str | None = ...,
        message: str | None = ...,
        payload: dict[str, Any] | None = ...,
    ) -> WorkflowDomainEvent: ...

    async def record_run_activity(
        self,
        *,
        account_id: str,
        workflow_id: str,
        run_id: str,
        event_type: str,
        workflow_version_id: str | None = ...,
        step_id: str | None = ...,
        actor_user_id: str | None = ...,
        origin_session_id: str | None = ...,
        origin_tool_call_id: str | None = ...,
        message: str | None = ...,
        payload: dict[str, Any] | None = ...,
    ) -> WorkflowDomainEvent: ...
