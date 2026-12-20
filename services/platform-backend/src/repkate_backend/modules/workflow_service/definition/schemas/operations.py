"""POST /workflows/operations — one envelope for create (blank or from a template) and edit, distinguished only by whether `workflow_id` is set."""


from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from repkate_backend.modules.workflow_service.authoring import Operation
from repkate_backend.shared.interactions import ClarificationItem


class WorkflowOperationsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: None -> create. Set -> edit that workflow (base_version_id required).
    workflow_id: str | None = Field(default=None, max_length=120)
    #: Create only: copy this template's document as the starting point.
    template_id: str | None = Field(default=None, max_length=120)
    #: Create only.
    name: str | None = Field(default=None, max_length=200)
    #: Required when editing — the version this batch was planned against.
    #: A mismatch at save time means someone else changed it first.
    base_version_id: str | None = Field(default=None, max_length=120)
    #: Caller-generated; lets a retried request be told apart from a second one.
    #: (Not yet enforced server-side — see the module docstring.)
    client_request_id: str = Field(min_length=8, max_length=64)
    dry_run: bool = False
    operations: list[Operation] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def check_envelope(self) -> WorkflowOperationsRequest:
        if self.workflow_id and self.template_id:
            raise ValueError("template_id is only valid when creating (workflow_id must be null)")
        if self.workflow_id and not self.base_version_id:
            raise ValueError("base_version_id is required when editing an existing workflow")
        if not self.workflow_id and not self.template_id and not self.operations:
            raise ValueError("nothing to create — give a template_id or at least one operation")
        return self


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    op: str
    label: str


class Problem(BaseModel):
    """One hard mapping error — the batch's write did not happen."""

    model_config = ConfigDict(extra="forbid")

    step_id: str
    field: str
    code: str
    message: str


class WorkflowOperationsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["applied", "preview", "rejected", "conflict"]
    created: bool = False
    workflow_id: str | None = None
    version_id: str | None = None
    current_version_id: str | None = None
    workflow_json: dict[str, Any] = Field(default_factory=dict)
    changes: list[Change] = Field(default_factory=list)
    #: Outstanding values (`required_missing` mapping errors) as render-ready
    #: clarification items — the same shape chat cards use. Soft: present on an
    #: `applied` response too, since they block publish, never the draft save.
    missing: list[ClarificationItem] = Field(default_factory=list)
    problems: list[Problem] = Field(default_factory=list)
