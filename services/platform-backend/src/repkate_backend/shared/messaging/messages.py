"""Queue message envelopes (cross-repo contract). Typed Pydantic models for every message that crosses the queue. The"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from repkate_backend.common.enums import EventType


class WorkflowInvocationRequested(BaseModel):
    """Scheduler trigger consumed by Workflow Invocation Service."""

    event_id: str = Field(alias="eventId")
    idempotency_key: str = Field(alias="idempotencyKey")
    account_id: str = Field(alias="accountId")
    source: Literal["scheduler"] = "scheduler"
    schedule_id: str = Field(alias="scheduleId")
    workflow_installation_id: str = Field(alias="workflowInstallationId")
    scheduled_time: datetime = Field(alias="scheduledTime")
    trigger_source_ref: str = Field(alias="triggerSourceRef")
    input_json: dict[str, Any] | None = Field(default=None, alias="inputJson")

    model_config = {"populate_by_name": True}


class BaseEnvelope(BaseModel):
    """Identifiers carried by every queue message."""

    event_id: str = Field(alias="eventId")
    idempotency_key: str = Field(alias="idempotencyKey")
    account_id: str = Field(alias="accountId")
    runtime_id: str | None = Field(default=None, alias="runtimeId")
    run_id: str = Field(alias="runId")
    workflow_id: str = Field(alias="workflowId")
    workflow_version_id: str = Field(alias="workflowVersionId")
    trace_id: str = Field(alias="traceId")

    model_config = {"populate_by_name": True}


class RunRequested(BaseEnvelope):
    """Published to ``runs:requested`` by the runs module."""

    workflow_installation_id: str = Field(alias="workflowInstallationId")
    scheduled_time: str | None = Field(default=None, alias="scheduledTime")
    triggered_by: str = Field(alias="triggeredBy")  # scheduler | webhook | user


class RunAssigned(BaseEnvelope):
    """Published to ``runtime:{account}:jobs`` by Runtime Master."""

    workflow_installation_id: str = Field(alias="workflowInstallationId")
    run_plan_ref: str = Field(alias="runPlanRef")
    workflow_package_ref: str = Field(alias="workflowPackageRef")
    portal_pack_versions: list[dict[str, Any]] = Field(
        default_factory=list, alias="portalPackVersions"
    )
    credential_refs: list[str] = Field(default_factory=list, alias="credentialRefs")
    policy: dict[str, Any] = Field(default_factory=dict)


class RuntimeEvent(BaseEnvelope):
    """Published to ``runtime:events`` by an account runtime."""

    event_type: EventType = Field(alias="eventType")
    step_id: str | None = Field(default=None, alias="stepId")
    action_id: str | None = Field(default=None, alias="actionId")
    agent_type: str | None = Field(default=None, alias="agentType")
    timestamp: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class RuntimeOutputDescriptor(BaseModel):
    """Opaque metadata for one file already written in the run workspace."""

    storage_path: str = Field(alias="storagePath", min_length=1, max_length=1000)
    artifact_type: Literal[
        "report",
        "screenshot",
        "download",
        "log",
        "trace",
        "debug_bundle",
        "extracted_data",
        "upload",
        "attachment",
        "other",
    ] = Field(default="other", alias="artifactType")
    filename: str | None = Field(default=None, max_length=500)
    mime_type: str | None = Field(default=None, alias="mimeType", max_length=255)

    model_config = {"populate_by_name": True, "extra": "forbid"}


class RuntimeNotificationDescriptor(BaseModel):
    """Provider-neutral notification intent; output bytes and credentials are excluded."""

    channel: Literal["email", "slack", "whatsapp", "sms"]
    recipient: str = Field(min_length=1, max_length=320)
    template_key: str = Field(alias="templateKey", min_length=1, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)

    model_config = {"populate_by_name": True, "extra": "forbid"}

    @field_validator("payload")
    @classmethod
    def reject_raw_credentials(cls, value: dict[str, Any]) -> dict[str, Any]:
        if _contains_sensitive_payload(value):
            raise ValueError("notification payload must contain opaque refs, not credentials")
        return value


class RuntimeUsageDescriptor(BaseModel):
    """Measured usage emitted by the account runtime for terminal billing."""

    runtime_seconds: Decimal = Field(default=Decimal(0), alias="runtimeSeconds", ge=0)
    browser_seconds: Decimal = Field(default=Decimal(0), alias="browserSeconds", ge=0)
    agent_actions: Decimal = Field(default=Decimal(0), alias="agentActions", ge=0)

    model_config = {"populate_by_name": True, "extra": "forbid"}


class TerminalRunPipelinePayload(BaseModel):
    """Terminal runtime payload consumed by backend post-run integrations."""

    outputs: list[RuntimeOutputDescriptor] = Field(default_factory=list, max_length=50)
    notification: RuntimeNotificationDescriptor | None = None
    usage: RuntimeUsageDescriptor = Field(default_factory=RuntimeUsageDescriptor)

    model_config = {"populate_by_name": True, "extra": "forbid"}


def _contains_sensitive_payload(value: object) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = str(key).lower()
            is_reference = normalized.endswith(("_id", "_ids", "_ref", "_refs"))
            if not is_reference and any(
                marker in normalized
                for marker in ("authorization", "credential", "password", "secret", "token")
            ):
                return True
            if _contains_sensitive_payload(item):
                return True
    if isinstance(value, list):
        return any(_contains_sensitive_payload(item) for item in value)
    return False
