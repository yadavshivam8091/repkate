"""The typed operations that author an AGENT workflow.

A different grammar from `authoring/operations.py`, deliberately kept apart: an
agent has no steps to insert, move or wire — it has prose, tools and ceilings —
and one endpoint validating two grammars is how an operation meant for one shape
quietly half-applies to the other. Four operations are genuinely shared (name,
triggers, declared inputs) and are IMPORTED rather than restated, so the two
unions can never drift on the parts they agree about.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..authoring.operations import (
    AddTriggerOperation,
    DeclareWorkflowInputOperation,
    RenameWorkflowOperation,
    SetWorkflowInputOperation,
)

JsonObject = dict[str, Any]


class SetInstructionsOperation(BaseModel):
    """Replace the WHOLE instruction text. Never a patch.

    Instructions are prose. A diff on prose is ambiguous to apply — which
    paragraph, and what if it moved? — and unrenderable in the plan card, which
    has to show the user the exact words the agent will be given. Whole value in,
    whole value shown, whole value approved.
    """

    model_config = ConfigDict(extra="forbid")

    op: Literal["set_instructions"] = "set_instructions"
    instructions: str = Field(min_length=1, max_length=8000)


class GrantToolOperation(BaseModel):
    """Let the agent call one capability."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["grant_tool"] = "grant_tool"
    capability_ref: str = Field(min_length=3, max_length=240)
    name: str | None = Field(default=None, max_length=120)
    #: Values the AUTHOR fixes. Pinned keys are removed from the schema the model
    #: sees, so pinning takes the decision away from the agent instead of asking
    #: it nicely — the only reliable way to bound where a tool can act.
    pinned_input: JsonObject = Field(default_factory=dict)


class RevokeToolOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["revoke_tool"] = "revoke_tool"
    capability_ref: str = Field(min_length=3, max_length=240)


class SetLimitsOperation(BaseModel):
    """Change some of the ceilings. Partial: an omitted field is left alone, so
    "give it more time" never silently resets the spend cap."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["set_limits"] = "set_limits"
    max_steps: int | None = Field(default=None, ge=1, le=100)
    max_spend_usd: Decimal | None = Field(default=None, ge=0)
    deadline_sec: int | None = Field(default=None, ge=1)
    approval_timeout_sec: int | None = Field(default=None, ge=60)

    @model_validator(mode="after")
    def check_not_empty(self) -> SetLimitsOperation:
        if not self.changes():
            raise ValueError("set_limits requires at least one limit")
        return self

    def changes(self) -> dict[str, Any]:
        """Only the limits this operation actually states.

        JSON mode: the result is written straight into the stored document, and
        a `Decimal` there is not serializable — it would pass every test in
        memory and fail at the moment of saving.
        """
        return self.model_dump(mode="json", exclude_none=True, exclude={"op"})


class SetOutputShapeOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["set_output_shape"] = "set_output_shape"
    output_schema: JsonObject = Field(default_factory=dict)


class RequireApprovalForOperation(BaseModel):
    """Ask the user before this tool runs."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["require_approval_for"] = "require_approval_for"
    capability_ref: str = Field(min_length=3, max_length=240)


class ClearApprovalForOperation(BaseModel):
    """Stop asking before this tool runs — only for a requirement the AUTHOR
    added. One the capability's own `safety` demands is re-derived at every save
    and comes straight back: authors override upward, never down."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["clear_approval_for"] = "clear_approval_for"
    capability_ref: str = Field(min_length=3, max_length=240)


class SetFailurePolicyOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["set_failure_policy"] = "set_failure_policy"
    #: `ask` is planned and NOT accepted here yet — see `AgentFailurePolicy`.
    on_ceiling: Literal["fail", "complete_partial"] = "fail"


AgentOperation = Annotated[
    SetInstructionsOperation
    | GrantToolOperation
    | RevokeToolOperation
    | SetLimitsOperation
    | SetOutputShapeOperation
    | RequireApprovalForOperation
    | ClearApprovalForOperation
    | SetFailurePolicyOperation
    | AddTriggerOperation
    | RenameWorkflowOperation
    | SetWorkflowInputOperation
    | DeclareWorkflowInputOperation,
    Field(discriminator="op"),
]
