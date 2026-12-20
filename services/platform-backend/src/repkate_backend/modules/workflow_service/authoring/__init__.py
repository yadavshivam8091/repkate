"""Operations-based authoring: the typed operation union, the applier that runs
a batch against a document, identity stamping, and the dependency scanner.
(The whole-document era's guards/dispatch/intent-guards are gone — every write
now arrives as `Operation[]` through `run_workflow_operations`.)
"""

from __future__ import annotations

from .apply import OperationFailure, OperationsFailed, apply_operations
from .identity import INITIAL_DOCUMENT_VERSION, apply_identity, slugify
from .operations import (
    AddStepOperation,
    AddTriggerOperation,
    Operation,
    RemoveStepOperation,
    RenameStepOperation,
    RenameWorkflowOperation,
    ReplaceStepOperation,
    SetWorkflowInputOperation,
    UpdateStepInputOperation,
)

__all__ = [
    "INITIAL_DOCUMENT_VERSION",
    "AddStepOperation",
    "AddTriggerOperation",
    "Operation",
    "OperationFailure",
    "OperationsFailed",
    "RemoveStepOperation",
    "RenameStepOperation",
    "RenameWorkflowOperation",
    "ReplaceStepOperation",
    "SetWorkflowInputOperation",
    "UpdateStepInputOperation",
    "apply_identity",
    "apply_operations",
    "slugify",
]
