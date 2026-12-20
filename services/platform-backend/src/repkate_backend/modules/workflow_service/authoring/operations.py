"""The typed operations a caller can submit to change a workflow document. Every value inside `input` is the document's own map.v1 format — a literal, a"""


from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

JsonObject = dict[str, Any]


class AddStepOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["add_step"] = "add_step"
    placement: Literal["append", "before", "after"] = "append"
    anchor_step_id: str | None = None
    #: Keep the id a step already had. Only a COPY should set this: a plan built
    #: from an existing workflow carries `{{$.steps.s4.output...}}` references
    #: in later steps and in the app's transformer, and letting the applier
    #: mint fresh ids (`stock_summary`, …) breaks every one of them silently.
    #: Collisions are still resolved by `_unique_step_id`, as for any other id.
    step_id: str | None = Field(default=None, max_length=120)
    capability_ref: str = Field(min_length=3, max_length=240)
    name: str | None = Field(default=None, max_length=200)
    input: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_anchor(self) -> AddStepOperation:
        if (self.anchor_step_id is None) != (self.placement == "append"):
            raise ValueError("anchor_step_id required for before/after, forbidden for append")
        return self


class RemoveStepOperation(BaseModel):
    """Removing a step that others read is ALLOWED, and their references become
    questions rather than errors.

    `unknown_step` is a soft code (see `_SOFT_CODES` in the operations service):
    the draft saves, and every field left pointing at the removed step comes back
    in `missing` for the user to fill in again. Rejecting the batch would strand
    someone mid-edit — unable to delete the step, because deleting it is what
    breaks the reference.

    This docstring used to claim the opposite ("the batch is rejected"), which is
    not what the code does and cost a reader an afternoon proving it."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["remove_step"] = "remove_step"
    step_id: str = Field(min_length=1, max_length=120)


class ReplaceStepOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["replace_step"] = "replace_step"
    step_id: str = Field(min_length=1, max_length=120)
    capability_ref: str = Field(min_length=3, max_length=240)
    name: str | None = Field(default=None, max_length=200)
    input: JsonObject = Field(default_factory=dict)

class RenameStepOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["rename_step"] = "rename_step"
    step_id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)


class UpdateStepInputOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["update_step_input"] = "update_step_input"
    step_id: str = Field(min_length=1, max_length=120)
    set: JsonObject = Field(default_factory=dict)
    remove: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_not_empty(self) -> UpdateStepInputOperation:
        if not self.set and not self.remove:
            raise ValueError("update_step_input requires set or remove")
        return self


class AddTriggerOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["add_trigger"] = "add_trigger"
    capability_ref: str = Field(min_length=3, max_length=240)
    name: str | None = Field(default=None, max_length=200)
    input: JsonObject = Field(default_factory=dict)
    replace_existing: bool = True
    # CHANGE the trigger, not add one beside it. `replace_existing` only drops a
    # trigger with this SAME capability_ref, so switching kinds (schedule → new
    # email) stacked two triggers and the UI kept summarising the old one. The
    # builder's trigger panel means "this is what starts it now" — replace_all
    # says so explicitly.
    replace_all: bool = False


class RenameWorkflowOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["rename_workflow"] = "rename_workflow"
    name: str = Field(min_length=1, max_length=200)


class SetWorkflowInputOperation(BaseModel):
    """Give a DECLARED workflow input its value — a template's blanks, or an
    input added earlier by name. Raises if the name was never declared."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["set_workflow_input"] = "set_workflow_input"
    name: str = Field(min_length=1, max_length=120)
    value: Any = None


class DeclareWorkflowInputOperation(BaseModel):
    """Declare an input the document does not have yet.

    `set_workflow_input` fills a blank a TEMPLATE already declared; there is no
    template when a workflow is copied from another account, so its inputs have
    to be declared before anything can be written into them. Without this,
    copying a workflow with declared inputs failed on the first
    `set_workflow_input` with "input not found".
    """

    model_config = ConfigDict(extra="forbid")

    op: Literal["declare_workflow_input"] = "declare_workflow_input"
    name: str = Field(min_length=1, max_length=120)
    type: str = Field(default="string", max_length=40)
    kind: Literal["scalar", "object", "artifact"] | None = None
    required: bool = True
    label: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=500)
    default: Any = None


Operation = Annotated[
    AddStepOperation
    | RemoveStepOperation
    | ReplaceStepOperation
    | RenameStepOperation
    | UpdateStepInputOperation
    | AddTriggerOperation
    | RenameWorkflowOperation
    | SetWorkflowInputOperation
    | DeclareWorkflowInputOperation,
    Field(discriminator="op"),
]
