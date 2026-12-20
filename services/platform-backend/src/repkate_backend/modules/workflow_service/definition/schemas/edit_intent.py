"""Typed workflow edit intents and atomic authoring plans."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..types import JsonValue

WorkflowEditOperation = Literal[
    "add_step",
    "remove_step",
    "modify_step",
    "move_step",
    "connect_steps",
    "rename_workflow",
    "update_schedule",
    "update_inputs",
]
StepPlacement = Literal["after", "before", "append"]


class WorkflowEditIntent(BaseModel):
    """The complete user-requested change represented by one edit tool call."""

    model_config = ConfigDict(extra="forbid")

    operation: WorkflowEditOperation
    target_step_id: str | None = Field(default=None, min_length=1, max_length=120)
    anchor_step_id: str | None = Field(default=None, min_length=1, max_length=120)
    source_step_id: str | None = Field(default=None, min_length=1, max_length=120)
    destination_step_id: str | None = Field(default=None, min_length=1, max_length=120)
    placement: StepPlacement | None = None
    desired_action: str | None = Field(default=None, min_length=1, max_length=500)
    requested_change: str | None = Field(default=None, min_length=1, max_length=1000)
    allow_duplicate: bool = False
    # remove_step only: "cascade" also removes every step that depends on the target.
    strategy: Literal["cascade"] | None = None
    when: dict[str, Any] | None = None
    params: dict[str, Any] | None = None

    @model_validator(mode="after")
    def require_operation_details(self) -> WorkflowEditIntent:
        if self.operation == "add_step":
            if not self.desired_action:
                raise ValueError("add_step requires desired_action")
            if self.placement is None:
                raise ValueError("add_step requires placement")
            if self.placement != "append" and not self.anchor_step_id:
                raise ValueError("before/after add_step requires anchor_step_id")
        elif self.operation in {"remove_step", "modify_step", "move_step"}:
            if not self.target_step_id:
                raise ValueError(f"{self.operation} requires target_step_id")
            if self.operation == "modify_step" and not self.requested_change:
                raise ValueError("modify_step requires requested_change")
            if self.operation == "move_step":
                if self.placement is None:
                    raise ValueError("move_step requires placement")
                if self.placement != "append" and not self.anchor_step_id:
                    raise ValueError("before/after move_step requires anchor_step_id")
        elif self.operation == "connect_steps":
            if not self.source_step_id or not self.destination_step_id:
                raise ValueError("connect_steps requires source_step_id and destination_step_id")
        elif self.operation in {"rename_workflow", "update_schedule", "update_inputs"}:
            if not self.requested_change:
                raise ValueError(f"{self.operation} requires requested_change")
        return self


class ExistingStepRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["existing"] = "existing"
    step_id: str = Field(..., min_length=1, max_length=120)


class NewStepRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["new"] = "new"
    local_step_key: str = Field(..., min_length=1, max_length=120)


StepRef = Annotated[ExistingStepRef | NewStepRef, Field(discriminator="kind")]


class LiteralBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["literal"] = "literal"
    value: JsonValue = None


class MissingBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["missing"] = "missing"
    question: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description=(
            "Concise contextual question asking the user for this exact missing value"
        ),
    )


class RefBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["ref"] = "ref"
    source: StepRef
    path: str = Field(..., min_length=1, max_length=500)


class TemplateBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["template"] = "template"
    template: str = Field(..., max_length=4096)
    vars: dict[str, RefBinding] = Field(default_factory=dict, max_length=32)


class CoalesceBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["coalesce"] = "coalesce"
    refs: list[RefBinding] = Field(..., min_length=2)


AuthoringBinding = Annotated[
    LiteralBinding | MissingBinding | RefBinding | TemplateBinding | CoalesceBinding,
    Field(discriminator="kind"),
]


class AuthoringBoolTree(BaseModel):
    """Typed authoring condition that lowers to the existing map.v1 boolean tree."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["equals", "all", "any", "not"]
    source: StepRef | None = None
    path: str | None = Field(default=None, min_length=1, max_length=500)
    value: str | int | float | bool | None = None
    conditions: list[AuthoringBoolTree] | None = None
    condition: AuthoringBoolTree | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> AuthoringBoolTree:
        if self.kind == "equals":
            if self.source is None or self.path is None:
                raise ValueError("equals condition requires source and path")
            if self.conditions is not None or self.condition is not None:
                raise ValueError("equals condition cannot contain child conditions")
        elif self.kind in {"all", "any"}:
            if not self.conditions:
                raise ValueError(f"{self.kind} condition requires non-empty conditions")
            if self.source is not None or self.path is not None or self.condition is not None:
                raise ValueError(f"{self.kind} condition only accepts conditions")
        else:
            if self.condition is None:
                raise ValueError("not condition requires condition")
            if self.source is not None or self.path is not None or self.conditions is not None:
                raise ValueError("not condition only accepts condition")
        return self


class InsertStepOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["insert_step"] = "insert_step"
    local_step_key: str = Field(..., min_length=1, max_length=120)
    capability_ref: str = Field(..., min_length=3, max_length=240)
    placement: StepPlacement = "append"
    anchor: StepRef | None = None
    name: str | None = Field(default=None, max_length=200)
    purpose: str | None = Field(default=None, max_length=500)
    params: dict[str, AuthoringBinding] = Field(default_factory=dict)
    when: AuthoringBoolTree | None = None
    routes: dict[Literal["true", "false"], list[StepRef]] | None = None

    @model_validator(mode="after")
    def validate_placement(self) -> InsertStepOperation:
        if self.placement == "append" and self.anchor is not None:
            raise ValueError("append insert_step must not have an anchor")
        if self.placement != "append" and self.anchor is None:
            raise ValueError("before/after insert_step requires an anchor")
        return self


class ReplaceStepOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["replace_step"] = "replace_step"
    target: ExistingStepRef
    capability_ref: str = Field(..., min_length=3, max_length=240)
    name: str | None = Field(default=None, max_length=200)
    purpose: str | None = Field(default=None, max_length=500)
    params: dict[str, AuthoringBinding] = Field(default_factory=dict)
    when: AuthoringBoolTree | None = None
    routes: dict[Literal["true", "false"], list[StepRef]] | None = None


class UpdateStepParamsOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["update_step_params"] = "update_step_params"
    target: StepRef
    params: dict[str, AuthoringBinding] = Field(..., min_length=1)


class ConnectStepsOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["connect_steps"] = "connect_steps"
    source: StepRef
    source_path: str = Field(..., min_length=1, max_length=500)
    target: StepRef
    target_param: str = Field(..., min_length=1, max_length=120)


class RemoveStepOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["remove_step"] = "remove_step"
    target: ExistingStepRef
    dependent_policy: Literal["ask", "rewire", "cascade"] = "ask"


class MoveStepOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["move_step"] = "move_step"
    target: ExistingStepRef
    placement: StepPlacement
    anchor: ExistingStepRef | None = None

    @model_validator(mode="after")
    def validate_placement(self) -> MoveStepOperation:
        if self.placement == "append" and self.anchor is not None:
            raise ValueError("append move_step must not have an anchor")
        if self.placement != "append" and self.anchor is None:
            raise ValueError("before/after move_step requires an anchor")
        return self


class RenameOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["rename"] = "rename"
    target: ExistingStepRef | None = None
    name: str = Field(..., min_length=1, max_length=200)


class SetScheduleOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["set_schedule"] = "set_schedule"
    cron: str | MissingBinding | None = None
    timezone: str = Field(default="UTC", min_length=1, max_length=100)


class EditInputsOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["edit_inputs"] = "edit_inputs"
    action: Literal["add", "remove"]
    name: str = Field(..., min_length=1, max_length=120)
    input_type: str = Field(default="string", min_length=1, max_length=40)
    required: bool = True


class RefineOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["refine"] = "refine"
    requested_change: str = Field(..., min_length=1, max_length=1000)


AuthoringOperation = Annotated[
    InsertStepOperation
    | ReplaceStepOperation
    | RemoveStepOperation
    | MoveStepOperation
    | UpdateStepParamsOperation
    | ConnectStepsOperation
    | RenameOperation
    | SetScheduleOperation
    | EditInputsOperation
    | RefineOperation,
    Field(discriminator="op"),
]


class WorkflowAuthoringPlan(BaseModel):
    """One atomic workflow mutation against one pinned base version."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["authoring_plan"] = "authoring_plan"
    base_workflow_version_id: str = Field(..., min_length=1, max_length=80)
    operations: list[AuthoringOperation] = Field(..., min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_local_keys(self) -> WorkflowAuthoringPlan:
        keys = [
            operation.local_step_key
            for operation in self.operations
            if isinstance(operation, InsertStepOperation)
        ]
        if len(keys) != len(set(keys)):
            raise ValueError("insert_step local_step_key values must be unique within the plan")
        return self


WorkflowAuthoringIntent = WorkflowEditIntent | WorkflowAuthoringPlan
