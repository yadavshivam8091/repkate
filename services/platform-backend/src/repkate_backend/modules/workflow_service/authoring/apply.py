"""Turn a typed `Operation` batch into a new workflow document. No model, no I/O. One function, one job: `apply_operations` runs each operation through the"""


from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .deterministic import (
    add_trigger,
    add_workflow_input,
    append_step,
    remove_step_by_id,
    remove_step_param,
    rename_step_by_id,
    rename_workflow_name,
    replace_step_capability,
    set_step_param_literal,
    set_workflow_input_value,
)
from .operations import (
    AddStepOperation,
    AddTriggerOperation,
    DeclareWorkflowInputOperation,
    Operation,
    RemoveStepOperation,
    RenameStepOperation,
    RenameWorkflowOperation,
    ReplaceStepOperation,
    SetWorkflowInputOperation,
    UpdateStepInputOperation,
)


@dataclass(frozen=True)
class OperationFailure:
    """Which operation in the batch failed, and why. The caller decides what to
    tell the user; this only reports where and what broke."""

    index: int
    op: str
    error: str


class OperationsFailed(Exception):
    """Raised by `apply_operations` when one operation in the batch cannot be
    applied. Carries the failure so the caller can report it — nothing before
    the failing operation is discarded by this function; whether a PARTIAL
    result is ever persisted is the caller's decision, not this one's."""

    def __init__(self, failure: OperationFailure, partial: dict[str, Any]) -> None:
        super().__init__(f"operation {failure.index} ({failure.op}) failed: {failure.error}")
        self.failure = failure
        self.partial = partial


def apply_operations(document: dict[str, Any], operations: list[Operation]) -> dict[str, Any]:
    """Apply every operation in order and return the resulting document.

    Stops at the first failure: later operations routinely reference steps an
    earlier one was meant to create or repoint, so continuing past a failure
    would build a document whose wiring points at something that was never
    applied. Raises `OperationsFailed` naming exactly which operation broke.
    """
    current = document
    for index, operation in enumerate(operations):
        try:
            current = _apply_one(current, operation)
        except Exception as exc:  # noqa: BLE001 — reported to the caller, not swallowed
            raise OperationsFailed(
                OperationFailure(index=index, op=operation.op, error=str(exc)), current
            ) from exc
    return current


def _apply_one(document: dict[str, Any], operation: Operation) -> dict[str, Any]:
    match operation:
        case AddStepOperation():
            return append_step(
                document,
                capability_ref=operation.capability_ref,
                name=operation.name or "",
                step_id=operation.step_id or "",
                inputs=operation.input,
                after=operation.anchor_step_id if operation.placement == "after" else None,
                before=operation.anchor_step_id if operation.placement == "before" else None,
            )
        case RemoveStepOperation():
            return remove_step_by_id(document, operation.step_id)
        case ReplaceStepOperation():
            return replace_step_capability(
                document,
                operation.step_id,
                capability_ref=operation.capability_ref,
                name=operation.name,
                inputs=operation.input,
            )
        case RenameStepOperation():
            return rename_step_by_id(document, operation.step_id, operation.name)
        case UpdateStepInputOperation():
            for field, value in operation.set.items():
                document = set_step_param_literal(document, operation.step_id, field, value)
            for field in operation.remove:
                document = remove_step_param(document, operation.step_id, field)
            return document
        case AddTriggerOperation():
            return add_trigger(
                document,
                capability_ref=operation.capability_ref,
                inputs=operation.input,
                replace_existing=operation.replace_existing,
                replace_all=operation.replace_all,
            )
        case RenameWorkflowOperation():
            return rename_workflow_name(document, operation.name)
        case DeclareWorkflowInputOperation():
            return add_workflow_input(
                document,
                name=operation.name,
                input_type=operation.type,
                required=operation.required,
                label=operation.label,
                description=operation.description,
                default=operation.default,
                kind=operation.kind,
            )
        case SetWorkflowInputOperation():
            return set_workflow_input_value(document, name=operation.name, value=operation.value)
    raise ValueError(f"unknown operation {operation.op!r}")  # unreachable: Operation is closed
