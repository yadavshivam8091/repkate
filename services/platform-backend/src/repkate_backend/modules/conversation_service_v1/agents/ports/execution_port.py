"""ExecutionPort — start, retry, cancel, pause, and activate workflow runs.

Mirrors RunsClient + InvocationsClient from the old conversation service.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from repkate_backend.common.pagination import Page


class WorkflowInvocationSource:
    web = "web"
    scheduler = "scheduler"
    whatsapp = "whatsapp"
    voice = "voice"
    api = "api"
    webhook = "webhook"
    admin = "admin"


class WorkflowInvocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    idempotency_key: str = Field(..., min_length=1, max_length=255)
    workflow_installation_id: str | None = Field(default=None, min_length=1, max_length=80)
    command: str | None = Field(default=None, min_length=1, max_length=4000)
    trigger_source_ref: str | None = Field(default=None, max_length=200)
    input_json: dict[str, object] | None = None

    @model_validator(mode="after")
    def require_workflow_or_command(self) -> WorkflowInvocationCreate:
        if self.workflow_installation_id is None and self.command is None:
            raise ValueError("workflow_installation_id or command is required")
        return self


@runtime_checkable
class RunListItem(Protocol):
    workflow_installation_id: str
    status: object
    queued_at: datetime


@runtime_checkable
class InvocationRun(Protocol):
    id: str
    status: object


@runtime_checkable
class Invocation(Protocol):
    run: InvocationRun | None


@runtime_checkable
class ExecutionPort(Protocol):
    """Contract for workflow execution lifecycle operations."""

    async def invoke(self, req: WorkflowInvocationCreate) -> Invocation: ...

    async def list_runs(self, *, active_only: bool, limit: int) -> Page[RunListItem]: ...

    async def record_skipped_run(
        self, *, workflow_id: str, reason: str, user_id: str,
    ) -> None: ...
