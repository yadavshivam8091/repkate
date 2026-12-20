"""Request/response schemas for the workflow execution HTTP surface."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from repkate_backend.modules.workflow_service.definition.types import JsonObject

from .constants import API_PREFIX
from .models import WorkflowRun, WorkflowRunResult, WorkflowRunStep


class RunWorkflowRequest(BaseModel):
    """Manually trigger a run of a workflow's live version — or, with ``trial``,
    of the current draft, which is how a part is tried once before it is switched on."""

    inputs: JsonObject = Field(default_factory=dict)
    #: Run the current draft once (falls back to the live version when nothing is pending).
    trial: bool = False
    #: A specific version to run instead of the live one.
    version_id: str | None = None
    #: Optional chat session to stream run events into (omit for a fire-and-forget run).
    session_id: str | None = None
    #: Optional client-supplied dedupe key (double-click guard); generated if omitted.
    idempotency_key: str | None = None


class RunAcceptedOut(BaseModel):
    """202 acknowledgement — the run is created asynchronously by the command worker."""

    accepted: bool = True
    workflow_id: str
    idempotency_key: str


class WorkflowRunListItemOut(BaseModel):
    """Lean run row for the run feed / list."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    #: Set on the account-wide feed (joined); null on the per-workflow list.
    workflow_name: str | None = None
    workflow_version_id: str | None
    status: str
    trigger_source: str
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime

    @classmethod
    def from_run(cls, run: WorkflowRun) -> WorkflowRunListItemOut:
        return cls.model_validate(run)

    @classmethod
    def from_run_named(cls, run: WorkflowRun, workflow_name: str | None) -> WorkflowRunListItemOut:
        item = cls.model_validate(run)
        item.workflow_name = workflow_name
        return item


class RunLinks(BaseModel):
    """The run's live/read endpoints — FE discovers URLs here, never hardcodes them."""

    stream: str
    events: str
    steps: str

    @classmethod
    def for_run(cls, run_id: str) -> RunLinks:
        base = f"{API_PREFIX}/runs/{run_id}"
        return cls(stream=f"{base}/stream", events=f"{base}/events", steps=f"{base}/steps")


class RunStepOut(BaseModel):
    """One scoreboard row: the step's CURRENT state (not history)."""

    model_config = ConfigDict(from_attributes=True)

    step_id: str
    step_label: str | None
    step_type: str | None
    #: pending | running | waiting | completed | failed | skipped
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    duration_ms: int | None
    attempt_count: int
    error_summary: str | None

    @classmethod
    def from_step(cls, step: WorkflowRunStep) -> RunStepOut:
        return cls.model_validate(step)


class WorkflowRunDetailOut(BaseModel):
    """Run row + its result (inputs, outputs, summary, error) for the detail view."""

    id: str
    workflow_id: str
    workflow_version_id: str | None
    status: str
    trigger_source: str
    triggered_by_user_id: str | None
    runtime_id: str | None
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime
    input_json: JsonObject = Field(default_factory=dict)
    outputs_json: list[JsonObject] = Field(default_factory=list)
    summary_json: JsonObject = Field(default_factory=dict)
    error_json: JsonObject | None = None
    #: FE resume cursor: replay `links.events?after_sequence=<this>` then stream.
    latest_event_sequence: int = 0
    links: RunLinks

    @classmethod
    def from_run(
        cls, run: WorkflowRun, result: WorkflowRunResult | None
    ) -> WorkflowRunDetailOut:
        return cls(
            id=run.id,
            workflow_id=run.workflow_id,
            workflow_version_id=run.workflow_version_id,
            status=run.status,
            trigger_source=run.trigger_source,
            triggered_by_user_id=run.triggered_by_user_id,
            runtime_id=run.runtime_id,
            started_at=run.started_at,
            ended_at=run.ended_at,
            created_at=run.created_at,
            input_json=dict(result.input_json) if result else {},
            outputs_json=list(result.outputs_json) if result else [],
            summary_json=dict(result.summary_json) if result else {},
            error_json=(result.error_json if result else None),
            latest_event_sequence=run.latest_event_sequence or 0,
            links=RunLinks.for_run(run.id),
        )
