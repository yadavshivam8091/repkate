"""Turn an `AgentOperation` batch into a new agent document. No model, no I/O.

Mirrors `authoring/apply.py` operation for operation — including its failure
reporting, which is imported rather than restated so a caller handles a failed
batch identically whichever grammar produced it.
"""

from __future__ import annotations

from typing import Any

from ..authoring.apply import OperationFailure, OperationsFailed
from ..authoring.deterministic import (
    add_trigger,
    add_workflow_input,
    rename_workflow_name,
    set_workflow_input_value,
)
from ..authoring.operations import (
    AddTriggerOperation,
    DeclareWorkflowInputOperation,
    RenameWorkflowOperation,
    SetWorkflowInputOperation,
)
from .deterministic import (
    grant_tool,
    revoke_tool,
    set_failure_policy,
    set_instructions,
    set_limits,
    set_output_shape,
    set_tool_approval,
)
from .operations import (
    AgentOperation,
    ClearApprovalForOperation,
    GrantToolOperation,
    RequireApprovalForOperation,
    RevokeToolOperation,
    SetFailurePolicyOperation,
    SetInstructionsOperation,
    SetLimitsOperation,
    SetOutputShapeOperation,
)


def apply_agent_operations(
    document: dict[str, Any], operations: list[AgentOperation]
) -> dict[str, Any]:
    """Apply every operation in order and return the resulting document.

    Stops at the first failure, for the same reason the workflow applier does: a
    later operation routinely addresses what an earlier one was meant to create
    (an approval rule on a tool granted two operations ago), so continuing past a
    failure builds a document describing something that never happened.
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


def _apply_one(document: dict[str, Any], operation: AgentOperation) -> dict[str, Any]:
    match operation:
        case SetInstructionsOperation():
            return set_instructions(document, operation.instructions)
        case GrantToolOperation():
            return grant_tool(
                document,
                capability_ref=operation.capability_ref,
                name=operation.name,
                pinned_input=operation.pinned_input,
            )
        case RevokeToolOperation():
            return revoke_tool(document, operation.capability_ref)
        case SetLimitsOperation():
            return set_limits(document, **operation.changes())
        case SetOutputShapeOperation():
            return set_output_shape(document, operation.output_schema)
        case RequireApprovalForOperation():
            return set_tool_approval(document, operation.capability_ref, required=True)
        case ClearApprovalForOperation():
            return set_tool_approval(document, operation.capability_ref, required=False)
        case SetFailurePolicyOperation():
            return set_failure_policy(document, operation.on_ceiling)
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
    raise ValueError(f"unknown operation {operation.op!r}")  # unreachable: the union is closed
