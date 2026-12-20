"""Workflow orchestration request schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..types import JsonObject
from .edit_intent import WorkflowAuthoringIntent

InputType = Literal["text", "template", "audio"]


class CompositionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_type: InputType = "text"
    text: str | None = Field(default=None, max_length=8000)
    steps: list[str] = Field(default_factory=list, max_length=100)
    template_id: str | None = Field(default=None, max_length=80)
    audio_transcript: str | None = Field(default=None, max_length=8000)
    name: str | None = Field(default=None, max_length=200)
    #: Answers to prior composer clarification questions, fed back on a resumed
    #: compose (each entry is "question -> answer" context for the planner).
    clarifications: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def require_source(self) -> CompositionInput:
        if not any((self.text, self.template_id, self.audio_transcript)):
            raise ValueError("one of text, template_id, or audio_transcript is required")
        return self


class ClarificationRequest(BaseModel):
    """Composer asks the user a question instead of producing a workflow.

    Doubles as the planner LLM's alternative structured output and the value the
    orchestration graph surfaces via the clarify node.
    """

    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, max_length=2000)
    field: str | None = Field(default=None, max_length=120)
    options: list[str] = Field(default_factory=list, max_length=20)


class ScheduleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cron_expression: str = Field(..., min_length=1, max_length=200)
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    input_json: JsonObject | None = None


class StartWorkflowOrchestrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inputs: CompositionInput
    # No explicit schedule on create — the schedule is authored into the draft
    # (parsed from the prompt at compose, or via an edit) and registered at deploy.
    session_id: str | None = Field(default=None, max_length=80)


class ContinueWorkflowOrchestrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inputs: JsonObject = Field(default_factory=dict)
    integration_refs: list[str] = Field(default_factory=list)
    credential_refs: list[str] = Field(default_factory=list)
    profile_refs: list[str] = Field(default_factory=list)
    approvals: list[str] = Field(default_factory=list)
    #: Answers to composer clarification questions; merged into the job's
    #: CompositionInput so the resumed compose honors them.
    clarifications: list[str] = Field(default_factory=list, max_length=50)


class EditWorkflowOrchestrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(..., min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=80)
    #: The caller's single, structured change. This is required at every write
    #: boundary so free-form instructions cannot bypass edit validation.
    intent: WorkflowAuthoringIntent


class DeployWorkflowOrchestrationRequest(BaseModel):
    """Commit the current draft: validate(gate) → provision → schedule → promote→live."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, max_length=80)
    #: Stable caller command identity. Retries return the original deploy job.
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)
    #: Force deploy even if an in-flight run exists on the live version (interrupts it).
    #: Dormant until the runtime agent creates runs (deferred), accepted now.
    force: bool = False


class RestoreWorkflowRequest(BaseModel):
    """Restore a previous version: clone its content into a new draft (then deploy)."""

    model_config = ConfigDict(extra="forbid")

    from_version_id: str = Field(..., min_length=1, max_length=80)
