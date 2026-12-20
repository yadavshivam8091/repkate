"""Workflow event service constants. The domain-event plane (see ``docs/architecture/WORKFLOW_CHAT_STREAM_PLAN.md``):"""

from __future__ import annotations

import enum
from typing import Final

#: The single logical domain topic. Consumers filter by event fields, never by
#: per-workflow/per-run topics (those exist only at the live-fanout edge).
WORKFLOW_DOMAIN_TOPIC: Final = "workflow.events"

#: AG-UI CUSTOM envelope names on the browser-facing workflow/run streams.
WORKFLOW_EVENT_NAME: Final = "workflow.event"
WORKFLOW_CONNECTION_EVENT_NAME: Final = "workflow.connection"

#: Streams share the workflow-orchestration URL base (one FE base for all workflow
#: URLs); a distinct OpenAPI tag groups the live-stream endpoints.
API_PREFIX: Final = "/api/v1/workflow-orchestration"
API_TAG: Final = "workflow-events"

#: Event types that are LIVE-ONLY: emitted on the stream but never replayed from
#: the DB catch-up read. HITL QUESTIONS are disposable — validation re-asks
#: whatever is still missing on the next step-add/provision pass, so replaying a
#: stale question would only resurrect noise. Answers stay replayable (history).
LIVE_ONLY_EVENT_TYPES: Final[frozenset[str]] = frozenset({"hitl.asked"})


def is_replayable(event_type: str) -> bool:
    """Whether ``event_type`` may be served from the DB catch-up read."""
    return event_type not in LIVE_ONLY_EVENT_TYPES


class RunEventType(enum.StrEnum):
    """V1 run-scoped domain event types (rows in ``run_activity_event``)."""

    run_started = "run.started"
    run_step_started = "run.step.started"
    run_step_finished = "run.step.finished"
    run_step_error = "run.step.error"
    run_completed = "run.completed"
    run_failed = "run.failed"
    run_cancelled = "run.cancelled"


class WorkflowActivityType(enum.StrEnum):
    """Authoring-scoped event types (rows in ``workflow_activity_event``).

    Only things that HAPPENED are logged: edits, stage transitions, validation
    outcomes, and given HITL answers. Open HITL questions are never replayed —
    they are live-stream-only (see ``LIVE_ONLY_EVENT_TYPES``).
    """

    version_created = "version.created"
    version_activated = "version.activated"
    step_added = "step.added"
    step_edited = "step.edited"
    step_removed = "step.removed"
    stage_changed = "stage.changed"
    validation_passed = "validation.passed"
    validation_failed = "validation.failed"
    hitl_answered = "hitl.answered"
