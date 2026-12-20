"""Workflow orchestration queue event schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from ..types import JsonObject


class OrchestrationEventMessage(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    event_id: str = Field(alias="eventId")
    idempotency_key: str = Field(alias="idempotencyKey")
    account_id: str = Field(alias="accountId")
    user_id: str = Field(alias="userId")
    orchestration_job_id: str = Field(alias="orchestrationJobId")
    workflow_id: str = Field(alias="workflowId")
    trace_id: str = Field(alias="traceId")
    phase: str
    event_type: str = Field(alias="eventType")
    detail: str | None = None
    payload: JsonObject = Field(default_factory=dict)
