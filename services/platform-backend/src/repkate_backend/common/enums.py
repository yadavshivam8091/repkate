"""Cross-cutting enumerations shared by multiple modules. Status and type vocabularies that appear in more than one module's models,"""

from __future__ import annotations

from enum import StrEnum


class RunStatus(StrEnum):
    """Lifecycle states of a workflow run (durable, in Postgres)."""

    QUEUED = "queued"
    ASSIGNED = "assigned"
    RUNNING = "running"
    WAITING_FOR_USER = "waiting_for_user"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class EventType(StrEnum):
    """Runtime event types emitted on the ``runtime:events`` stream."""

    RUNTIME_HEARTBEAT = "RUNTIME_HEARTBEAT"
    RUN_STARTED = "RUN_STARTED"
    STEP_STARTED = "STEP_STARTED"
    AGENT_ACTION_STARTED = "AGENT_ACTION_STARTED"
    AGENT_ACTION_COMPLETED = "AGENT_ACTION_COMPLETED"
    AGENT_ACTION_FAILED = "AGENT_ACTION_FAILED"
    ARTIFACT_CREATED = "ARTIFACT_CREATED"
    PROFILE_CONNECTED = "PROFILE_CONNECTED"
    OTP_REQUIRED = "OTP_REQUIRED"
    RUN_COMPLETED = "RUN_COMPLETED"
    RUN_FAILED = "RUN_FAILED"
    RUN_INTERRUPTED = "RUN_INTERRUPTED"
