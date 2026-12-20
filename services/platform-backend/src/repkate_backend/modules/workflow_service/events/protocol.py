"""The workflow domain event envelope + its AG-UI wire adapter. ``WorkflowDomainEvent`` is the stable, transport-agnostic event shape persisted in"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from repkate_backend.common.ids import new_id

from .constants import WORKFLOW_CONNECTION_EVENT_NAME, WORKFLOW_EVENT_NAME


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class WorkflowDomainEvent(BaseModel):
    """One domain event on the ``workflow.events`` topic (run-scoped when ``run_id`` set)."""

    event_id: str = Field(default_factory=lambda: new_id("event"))
    account_id: str
    workflow_id: str
    workflow_version_id: str | None = None
    run_id: str | None = None
    step_id: str | None = None
    event_type: str
    sequence: int = 0
    timestamp: str = Field(default_factory=utc_now_iso)
    actor_user_id: str | None = None
    origin_session_id: str | None = None
    origin_tool_call_id: str | None = None
    message: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class AGUIWorkflowEventAdapter:
    """Serializes domain events into AG-UI-compatible ``CUSTOM`` envelopes."""

    @staticmethod
    def workflow_event(event: WorkflowDomainEvent) -> dict[str, Any]:
        return {
            "type": "CUSTOM",
            "name": WORKFLOW_EVENT_NAME,
            "value": event.model_dump(mode="json"),
        }

    @staticmethod
    def connection_event(*, stream_id: str, active_subscribers: int) -> dict[str, Any]:
        return {
            "type": "CUSTOM",
            "name": WORKFLOW_CONNECTION_EVENT_NAME,
            "value": {
                "event_id": new_id("event"),
                "event_type": "workflow.stream.connected",
                "stream_id": stream_id,
                "active_subscribers": active_subscribers,
                "timestamp": utc_now_iso(),
            },
        }
