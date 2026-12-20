"""User interaction API and service contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .user_interaction_models import UserInteractionStatus, UserInteractionType


class UserInteractionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interaction_type: UserInteractionType
    source_ref: str = Field(..., min_length=1, max_length=160)
    prompt_json: dict[str, Any] = Field(default_factory=dict)
    side_effecting: bool = False
    parent_run_class: str | None = Field(default=None, max_length=40)
    expires_at: datetime | None = None


class UserInteractionComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response_json: dict[str, Any] = Field(default_factory=dict)


class UserInteractionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    user_id: str | None
    interaction_type: UserInteractionType
    source_ref: str
    interaction_key: str | None = None
    run_id: str | None = None
    op_id: str | None = None
    protocol: str | None = None
    status: UserInteractionStatus
    prompt_json: dict[str, Any]
    context_json: dict[str, Any] = Field(default_factory=dict)
    agui_interrupt_json: dict[str, Any] = Field(default_factory=dict)
    required_refs_json: list[str] = Field(default_factory=list)
    output_bindings_json: dict[str, str] = Field(default_factory=dict)
    response_json: dict[str, Any] | None

    @field_validator(
        "context_json", "agui_interrupt_json", "output_bindings_json", mode="before"
    )
    @classmethod
    def _null_json_object(cls, value: Any) -> Any:
        # non-nullable JSONB columns read as None on a pre-flush ORM object
        return {} if value is None else value

    @field_validator("required_refs_json", mode="before")
    @classmethod
    def _null_json_array(cls, value: Any) -> Any:
        return [] if value is None else value
    side_effecting: bool
    parent_run_class: str | None
    expires_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RuntimeInteractionCreate(BaseModel):
    """Wire contract consumed by ``runtime.hitl.interactions.InteractionRequest``."""

    model_config = ConfigDict(extra="forbid")

    protocol: str = "ag-ui"
    interaction_key: str = Field(..., min_length=1, max_length=300)
    run_id: str = Field(..., min_length=1, max_length=80)
    workflow_id: str = Field(..., min_length=1, max_length=80)
    workflow_version_id: str = Field(default="", max_length=80)
    trace_id: str = Field(default="", max_length=80)
    op_id: str = Field(..., min_length=1, max_length=200)
    step_id: str = Field(..., min_length=1, max_length=200)
    kind: str = Field(..., min_length=1, max_length=80)
    status: str = "pending"
    expires_at: datetime | None = None
    prompt: str | None = Field(default=None, max_length=4000)
    context_json: dict[str, Any] = Field(default_factory=dict)
    agui_interrupt: dict[str, Any] = Field(default_factory=dict)
    required_refs: list[str] = Field(default_factory=list)
    output_bindings: dict[str, str] = Field(default_factory=dict)


class RuntimeInteractionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interaction_key: str = Field(..., min_length=1, max_length=300)
    run_id: str = Field(..., min_length=1, max_length=80)
    op_id: str = Field(..., min_length=1, max_length=200)
    status: str = Field(..., min_length=1, max_length=40)
    value_json: Any = None
    submitted_at: datetime | None = None


class RuntimeInteractionOut(BaseModel):
    interaction_key: str
    interaction_id: str
    status: str
