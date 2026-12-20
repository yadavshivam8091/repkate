"""The ordinary workflow kind: its blank document, its applier, its validator.

Every name here is referenced from `kinds/__init__.py`'s registry literal — this
module holds implementations, the registry holds the mapping.
"""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from typing import TYPE_CHECKING, Any

from ..authoring import apply_operations
from ..authoring.operations import Operation
from ..definition.schemas.workflow_json import CURRENT_SCHEMA_VERSION
from ..mapping import (
    CapabilitySchemas,
    MappingError,
    MappingValidationResult,
    OpSpec,
    RouteError,
    lower_pointers,
    validate_ops,
    validate_published_outputs,
)

if TYPE_CHECKING:
    from ..catalog.entry import CapabilityCatalogEntry

#: The workflow grammar: the operation union an author writes, and the applier
#: that runs a batch of them. Imported rather than restated — the registry names them,
#: it does not own them.
operations = Operation
apply = apply_operations

#: What a create starts from when there is no template.
BLANK_DOCUMENT: dict[str, Any] = {
    "schemaVersion": CURRENT_SCHEMA_VERSION,
    "workflowId": "new_workflow",
    "version": "1.0",
    "name": "New Workflow",
    "steps": [],
    "inputs": [],
}


def blank() -> dict[str, Any]:
    """A fresh copy of the starting document (callers mutate it)."""
    return deepcopy(BLANK_DOCUMENT)


async def derive_nothing(document: dict[str, Any], catalog: Any) -> dict[str, Any]:
    """No catalog facts are stamped onto an ordinary workflow document at save.

    The ones it needs — the requirements manifest, each step's output shape —
    are stamped by `WorkflowAdapter`, on the same path for both kinds, so
    duplicating them here would be a second source of the same truth.
    """
    return document


def validate(
    raw: dict[str, Any], catalog_entries: Sequence[CapabilityCatalogEntry]
) -> MappingValidationResult:
    """Translate the workflow document into the shared validator's input shape."""
    raw_steps = raw.get("steps")
    if not isinstance(raw_steps, list):
        error = MappingError(
            op_id="workflow",
            where="steps",
            code="steps_invalid",
            message="workflow steps must be a list",
        )
        return MappingValidationResult(errors=[error], guards={})

    steps = [step for step in raw_steps if isinstance(step, dict)]
    if len(steps) != len(raw_steps):
        error = MappingError(
            op_id="workflow",
            where="steps",
            code="steps_invalid",
            message="every workflow step must be an object",
        )
        return MappingValidationResult(errors=[error], guards={})

    identity_errors = _capability_identity_errors(steps)
    route_errors = _route_capability_errors(steps)
    try:
        guards = lower_pointers(steps)
    except (RouteError, KeyError) as exc:
        error = MappingError(
            op_id=_route_error_op_id(exc),
            where="pointers",
            code="route_error",
            message=str(exc),
        )
        return MappingValidationResult(
            errors=[*identity_errors, *route_errors, error], guards={}
        )

    catalog = _catalog_view(catalog_entries)
    ops: list[OpSpec] = []
    ref_errors: list[MappingError] = []
    # Triggers lower ahead of the steps they precede: their inputs are
    # checked, and steps may reference their output like any producer's.
    raw_triggers = raw.get("triggers")
    for trigger in raw_triggers if isinstance(raw_triggers, list) else []:
        if not isinstance(trigger, dict):
            continue
        capability_ref = _capability_ref(trigger)
        trigger_id = str(trigger.get("id", ""))
        if not capability_ref or not trigger_id:
            ref_errors.append(
                MappingError(
                    op_id=trigger_id or "workflow",
                    where="capability_ref",
                    code="missing_capability_ref",
                    message=f"trigger {trigger_id!r} has no id or capability_ref",
                )
            )
            continue
        ops.append(
            OpSpec(
                op_id=trigger_id,
                capability_ref=capability_ref,
                params=_params(trigger),
                # A trigger is what starts the run, so it is never conditional.
                when=None,
                is_trigger=True,
            )
        )
    for step in steps:
        op_id = str(step.get("id", ""))
        capability_ref = _capability_ref(step)
        if not capability_ref:
            ref_errors.append(
                MappingError(
                    op_id=op_id or "workflow",
                    where="capability_ref",
                    code="missing_capability_ref",
                    message=(
                        f"step {op_id!r} has no capability_ref/capabilityRef and no "
                        "category+provider+action — composite `substeps` steps are not "
                        "yet supported by deploy-time validation"
                    ),
                )
            )
            continue
        ops.append(
            OpSpec(
                op_id=op_id,
                capability_ref=capability_ref,
                params=_params(step),
                when=guards.get(op_id),
            )
        )
    inputs_schema = _inputs_schema(raw.get("inputs"))
    errors = validate_ops(
        ops,
        inputs_schema=inputs_schema,
        catalog=catalog,
    )
    raw_outputs = raw.get("output", {})
    if isinstance(raw_outputs, dict):
        output_errors = validate_published_outputs(
            raw_outputs,
            ops,
            inputs_schema=inputs_schema,
            catalog=catalog,
        )
    else:
        output_errors = [
            MappingError(
                op_id="workflow",
                where="outputs",
                code="outputs_invalid",
                message="workflow outputs must be an object",
            )
        ]
    return MappingValidationResult(
        errors=[
            *identity_errors,
            *route_errors,
            *ref_errors,
            *errors,
            *output_errors,
        ],
        guards=guards,
    )


def _catalog_view(
    catalog_entries: Sequence[CapabilityCatalogEntry],
) -> dict[str, CapabilitySchemas]:
    catalog: dict[str, CapabilitySchemas] = {}
    for entry in catalog_entries:
        safety = entry.safety
        catalog[entry.capability_ref] = CapabilitySchemas(
            input_schema=entry.input_schema,
            output_schema=entry.output_schema,
            category=entry.category,
            side_effecting=entry.side_effecting,
            safety=safety,
        )
    return catalog


def _capability_ref(step: dict[str, Any]) -> str:
    value = step.get("capabilityRef", step.get("capability_ref"))
    return str(value) if value is not None else ""


def _capability_identity_errors(steps: list[dict[str, Any]]) -> list[MappingError]:
    errors: list[MappingError] = []
    for step in steps:
        capability_ref = _capability_ref(step)
        if not capability_ref:
            continue
        parts = capability_ref.split(".")
        op_id = str(step.get("id", "workflow"))
        if len(parts) != 3 or not all(parts):
            errors.append(
                MappingError(
                    op_id=op_id,
                    where="capability_ref",
                    code="capability_ref_invalid",
                    message="capabilityRef must use category.provider.action",
                )
            )
            continue
        supplied = (step.get("category"), step.get("provider"), step.get("action"))
        expected = tuple(parts)
        if any(value is not None for value in supplied) and supplied != expected:
            errors.append(
                MappingError(
                    op_id=op_id,
                    where="capability_ref",
                    code="capability_identity_mismatch",
                    message=(
                        "category/provider/action must match capabilityRef; "
                        f"expected {expected!r}, got {supplied!r}"
                    ),
                )
            )
    return errors


def _params(step: dict[str, Any]) -> dict[str, Any]:
    value = step.get("input")
    return value if isinstance(value, dict) else {}


def _inputs_schema(raw_inputs: object) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    required: list[str] = []
    if not isinstance(raw_inputs, list):
        raw_inputs = []
    for value in raw_inputs:
        if not isinstance(value, dict):
            continue
        name = value.get("name")
        if not isinstance(name, str) or not name:
            continue
        properties[name] = _input_field_schema(value)
        if value.get("required", True):
            required.append(name)
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


def _input_field_schema(spec: dict[str, Any]) -> dict[str, Any]:
    input_type = spec.get("type", "string")
    if input_type == "file":
        return {
            "type": "object",
            "kind": "artifact",
            "required": ["artifactRef", "sha256", "size", "mediaType", "filename"],
            "properties": {
                "artifactRef": {"type": "string"},
                "sha256": {"type": "string"},
                "size": {"type": "integer"},
                "mediaType": {"type": "string"},
                "filename": {"type": "string"},
            },
            "additionalProperties": False,
        }
    if input_type == "number":
        return {"type": "number", "kind": "scalar"}
    if input_type == "boolean":
        return {"type": "boolean", "kind": "scalar"}
    if input_type in {"date", "datetime"}:
        return {
            "type": "string",
            "format": "date" if input_type == "date" else "date-time",
            "kind": "scalar",
        }
    if input_type == "json":
        return {"kind": "object"}
    return {"type": "string", "kind": "scalar"}


def _route_capability_errors(steps: list[dict[str, Any]]) -> list[MappingError]:
    errors: list[MappingError] = []
    for step in steps:
        if step.get("then") is None and step.get("else") is None:
            continue
        capability_ref = _capability_ref(step)
        if capability_ref.startswith("logic.condition."):
            continue
        errors.append(
            MappingError(
                op_id=str(step.get("id", "workflow")),
                where="then",
                code="branch_requires_condition",
                message="then/else may only be declared on a logic.condition capability",
            )
        )
    return errors


def _route_error_op_id(exc: Exception) -> str:
    message = str(exc)
    if message.startswith("step '"):
        _, _, tail = message.partition("step '")
        op_id, _, _ = tail.partition("'")
        return op_id or "workflow"
    return "workflow"
