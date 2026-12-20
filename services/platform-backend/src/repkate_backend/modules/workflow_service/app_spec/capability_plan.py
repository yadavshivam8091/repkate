"""One capability → the operations that make it a workflow.

An app section can be backed by a single connector or agent capability rather
than a whole workflow ("Look up a GSTIN", "Draft a reply"). Nothing in the
platform executes a lone capability: the engine runs a plan compiled from a
workflow document, credentials resolve at plan-compile, and an app's rows are
projected from RUNS. So a capability-backed section is encoded as a one-step
workflow — which is what "one connector with its inputs and outputs" already is.

This module only builds the operations. `run_workflow_operations` validates and
persists them, exactly as it does for a template, so there is still one writer
and the mapping validator still sees everything.

Deliberately no model call: the capability's `input_schema` is the whole story.

Proved by `tests/unit/test_capability_plan.py`, which runs these operations
through the real applier and re-parses the result as `workflow.v1`.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.common.labels import humanise

#: The step every synthesised workflow has. Fixed, so a later edit — or an app
#: transformer binding `{{$.steps.s_run.output.x}}` — can rely on it.
STEP_ID = "s_run"

#: JSON-Schema type → workflow input type. `integer` collapses to `number`
#: because `logic.condition.evaluate`'s operands do not accept `integer` and it
#: is not a workflow input type either, so an `integer` input is a dead end
#: (TEMPLATE_RULES R6).
_TYPES = {
    "string": "string",
    "number": "number",
    "integer": "number",
    "boolean": "boolean",
    "array": "array",
    "object": "object",
}


def _field_type(schema: Any) -> str:
    """The declared type, tolerating the union spellings the catalogue carries."""
    if not isinstance(schema, dict):
        return "string"
    declared = schema.get("type")
    if isinstance(declared, list):
        # `["string", "null"]` and friends — the first concrete type wins.
        declared = next((entry for entry in declared if entry != "null"), None)
    return _TYPES.get(str(declared), "string")


#: Words our audience writes in capitals, and would not recognise otherwise.
#: A field called `gstin` labelled "Gstin" reads as a typo to an accountant who
#: writes GSTIN twenty times a day. Only genuine acronyms belong here.
#: Shared with the app screens' column labels — see `common.labels`. It lived
#: here alone, which is why a field read "GSTIN" on this form and "Gstin" as the
#: column header on the screen the form fills in.
_humanise = humanise


def step_name_for(capability_ref: str) -> str:
    """`connector.gstn.verify_gstin` → "Gstn · Verify gstin".

    The provider's real display name lives on the provider row, which this side
    does not join, and the SECTION carries the name a user actually reads — so a
    humanised ref is enough for the canvas and the run timeline.
    """
    parts = str(capability_ref).split(".")
    if len(parts) >= 3:
        return f"{_humanise(parts[1])} · {_humanise('.'.join(parts[2:]))}"
    return _humanise(parts[-1]) if parts else "Run it"


def setup_plan(
    *,
    capability_ref: str,
    input_schema: dict[str, Any] | None,
    values: dict[str, Any] | None = None,
    workflow_name: str | None = None,
    step_name: str | None = None,
) -> list[dict[str, Any]]:
    """The operations that turn one capability into a one-step workflow.

    Every declared field becomes a workflow input the step reads back, so the
    section's form is the capability's own contract and the mapping validator
    can prove each binding. `declare_workflow_input` rather than
    `set_workflow_input`: there is no template here, so nothing has declared
    them yet.

    `workflow_name` names the document — the section's own name, so the workflow
    behind a capability section is identifiable rather than a row of "New
    Workflow"s. `step_name` is the STEP's label ("App · action"), a different
    thing: one is what the section is called, the other is what happens in it.

    `values` are what the person filled in at setup. A filled field gets that
    value as its DEFAULT, so the section's form does not ask for it again; a
    field left out has no default and the form asks every run. **The absence of
    a default IS the "fix it or ask each time" decision** — nothing else records
    it, so nothing else can disagree with it.

    Optional fields are declared too — a form that silently dropped them would
    make half of most capabilities unreachable — but they carry `required:
    false`, which is what lets the UI fold them away.
    """
    schema = input_schema if isinstance(input_schema, dict) else {}
    filled = values if isinstance(values, dict) else {}
    properties = schema.get("properties")
    properties = properties if isinstance(properties, dict) else {}
    required = schema.get("required")
    required_names = {str(name) for name in required} if isinstance(required, list) else set()

    # There is no template here, so the document starts from the empty one —
    # which is literally named "New Workflow". Nothing else renames it, so
    # without this the section's workflow is unidentifiable in a list of them.
    operations: list[dict[str, Any]] = []
    if workflow_name:
        operations.append({"op": "rename_workflow", "name": workflow_name[:200]})
    step_input: dict[str, Any] = {}

    # Required first: the form reads top-to-bottom and the answers that matter
    # should not sit under the optional ones.
    ordered = sorted(properties.items(), key=lambda item: item[0] not in required_names)

    for name, field in ordered:
        field_type = _field_type(field)
        declare: dict[str, Any] = {
            "op": "declare_workflow_input",
            "name": name,
            "type": field_type,
            "required": name in required_names,
            "label": _humanise(name),
        }
        if field_type in ("object", "array"):
            declare["kind"] = "object" if field_type == "object" else "scalar"
        description = field.get("description") if isinstance(field, dict) else None
        if isinstance(description, str) and description.strip():
            declare["description"] = description.strip()[:500]
        # Filled at setup → carry it as the default, and the form stops asking.
        # A blank string is NOT an answer: it would fix the field to "" forever
        # and the person could never supply it, which is the opposite of intent.
        if name in filled and filled[name] not in (None, ""):
            declare["default"] = filled[name]
        operations.append(declare)
        step_input[name] = "{{$.inputs." + name + "}}"

    operations.append(
        {
            "op": "add_step",
            "step_id": STEP_ID,
            "capability_ref": capability_ref,
            "name": step_name or step_name_for(capability_ref),
            "input": step_input,
        }
    )
    return operations
