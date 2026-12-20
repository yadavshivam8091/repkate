"""capability_plan — one capability becomes a one-step workflow.

An app section can be backed by a single connector or agent ("Look up a GSTIN")
rather than a whole workflow. Nothing in the platform executes a lone
capability, so the section is encoded as a one-step workflow document. These
tests prove the translation produces operations the REAL applier accepts and a
document that still parses as `workflow.v1` — because the whole point of the
encoding is that nothing downstream has to know a capability section exists.
"""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from repkate_backend.modules.workflow_service.app_spec.capability_plan import (
    STEP_ID,
    setup_plan,
    step_name_for,
)
from repkate_backend.modules.workflow_service.authoring import Operation, apply_operations
from repkate_backend.modules.workflow_service.definition.schemas.workflow_json import (
    WorkflowJson,
)

_OPS = TypeAdapter(list[Operation])

_GSTIN_SCHEMA = {
    "type": "object",
    "properties": {
        "note": {"type": "string", "description": "Anything to record"},
        "gstin": {"type": "string", "description": "The 15-character GSTIN"},
    },
    "required": ["gstin"],
}


def _empty_doc() -> dict:
    """What `run_workflow_operations` starts from when there is no template."""
    return {
        "schemaVersion": "workflow.v1",
        "workflowId": "wf_new",
        "version": "1.0.0",
        "name": "Check a GST number",
        "inputs": [],
        "steps": [],
    }


def _build(
    schema: dict | None, values: dict | None = None, ref: str = "connector.gstn.verify_gstin"
):
    """Run the plan through the real applier, as the real writer would."""
    document = _empty_doc()
    operations = _OPS.validate_python(
        setup_plan(capability_ref=ref, input_schema=schema, values=values)
    )
    return apply_operations(document, operations)


def test_the_operations_are_ones_the_real_applier_accepts() -> None:
    """The plan is only useful if `run_workflow_operations` can apply it — so it
    is validated against the live `Operation` union, not a copy of it."""
    operations = setup_plan(
        capability_ref="connector.gstn.verify_gstin", input_schema=_GSTIN_SCHEMA
    )
    parsed = _OPS.validate_python(operations)
    assert [op.op for op in parsed] == [
        "declare_workflow_input",
        "declare_workflow_input",
        "add_step",
    ]


def test_it_produces_a_document_that_still_parses_as_workflow_v1() -> None:
    """The encoding's whole promise: downstream cannot tell this from any other
    workflow. If it does not parse, the plan compiler never sees it."""
    document = _build(_GSTIN_SCHEMA)
    parsed = WorkflowJson.model_validate(document)
    assert len(parsed.steps) == 1
    assert parsed.steps[0].id == STEP_ID


def test_every_declared_field_is_reachable_from_the_step() -> None:
    """A field the form can fill but the step never reads is a dead control —
    the user answers a question that changes nothing."""
    document = _build(_GSTIN_SCHEMA)
    declared = {item["name"] for item in document["inputs"]}
    read = set(document["steps"][0]["input"])
    assert declared == read == {"gstin", "note"}
    for name in declared:
        assert document["steps"][0]["input"][name] == f"{{{{$.inputs.{name}}}}}"


def test_a_filled_value_becomes_a_default_and_a_blank_one_does_not() -> None:
    """THE fix-or-ask decision, and it is carried by nothing but the presence of
    a default: filled at setup means the form stops asking, left out means it
    asks every run. No flag records this, so no flag can contradict it."""
    document = _build(_GSTIN_SCHEMA, values={"gstin": "27AAAPL1234C1ZV"})
    by_name = {item["name"]: item for item in document["inputs"]}
    assert by_name["gstin"].get("default") == "27AAAPL1234C1ZV"
    assert "default" not in by_name["note"] or by_name["note"]["default"] is None


def test_a_blank_is_not_an_answer() -> None:
    """Fixing a field to "" would make it unfillable forever — the opposite of
    what leaving it blank means."""
    document = _build(_GSTIN_SCHEMA, values={"gstin": "", "note": None})
    for item in document["inputs"]:
        assert item.get("default") in (None, ...), item


def test_required_fields_come_first() -> None:
    """The form reads top to bottom; the answers that matter must not sit under
    the optional ones."""
    document = _build(_GSTIN_SCHEMA)
    assert [item["name"] for item in document["inputs"]] == ["gstin", "note"]


def test_integer_never_reaches_a_workflow_input() -> None:
    """`integer` is not a workflow input type and `logic.condition.evaluate`'s
    operands reject it, so an integer input is a dead end (R6)."""
    document = _build({"properties": {"year": {"type": "integer"}}})
    assert document["inputs"][0]["type"] == "number"


def test_a_capability_with_no_inputs_is_still_a_legal_workflow() -> None:
    """ "List my Tally companies" takes nothing. It must still be a document."""
    document = _build(None, ref="connector.tally.list_companies")
    WorkflowJson.model_validate(document)
    assert document["inputs"] == []
    assert document["steps"][0]["input"] == {}


@pytest.mark.parametrize(
    ("declared", "expected"),
    [(["string", "null"], "string"), (["array", "null"], "array"), (None, "string")],
)
def test_union_and_missing_types_fall_back_to_something_bindable(declared, expected) -> None:
    """The catalogue carries both spellings; an unmappable type would make the
    field unusable rather than merely untyped."""
    document = _build({"properties": {"field": {"type": declared} if declared else {}}})
    assert document["inputs"][0]["type"] == expected


def test_step_name_reads_as_app_then_action() -> None:
    """R5: a connector step leads with the app. Brand casing comes from the
    caller when it has it — the catalogue's display name lives on the provider
    row, which this side does not join."""
    assert step_name_for("connector.gstn.verify_gstin") == "GSTN · Verify GSTIN"
    assert (
        setup_plan(
            capability_ref="connector.whatsapp.send_message",
            input_schema=None,
            step_name="WhatsApp · Send a message",
        )[-1]["name"]
        == "WhatsApp · Send a message"
    )


def test_a_hostile_schema_cannot_produce_an_invalid_document() -> None:
    """Catalogue rows are 7,718 generated entries; a malformed schema must
    degrade, not crash the app-creation request."""
    for schema in ({"properties": "not a dict"}, {"properties": {}}, {}, {"required": "nope"}):
        document = _build(schema)  # type: ignore[arg-type]
        WorkflowJson.model_validate(document)


def test_a_field_name_the_document_cannot_hold_is_refused_not_smuggled() -> None:
    """A generated catalogue could carry a field name longer than the operation
    allows. Better a loud validation error at create time than a half-built
    workflow."""
    with pytest.raises(ValidationError):
        _OPS.validate_python(
            setup_plan(capability_ref="connector.x.y", input_schema={"properties": {"n" * 200: {}}})
        )


def test_the_workflow_is_named_after_the_section() -> None:
    """The empty document is literally named "New Workflow" and nothing else
    renames it — so without this, every capability section's workflow is
    indistinguishable in a list of them. Found on a real end-to-end create."""
    document = _empty_doc()
    operations = _OPS.validate_python(
        setup_plan(
            capability_ref="connector.gstn.verify_gstin",
            input_schema=_GSTIN_SCHEMA,
            workflow_name="Check a GST number",
        )
    )
    result = apply_operations(document, operations)
    assert result["name"] == "Check a GST number"
    # The STEP keeps its own name — the two are different things.
    assert result["steps"][0]["name"] == "GSTN · Verify GSTIN"


def test_without_a_name_nothing_is_renamed() -> None:
    """Callers that genuinely have no name should not get an empty one."""
    ops = setup_plan(capability_ref="connector.gstn.verify_gstin", input_schema=None)
    assert [op["op"] for op in ops] == ["add_step"]


def test_labels_use_the_capitals_our_users_write() -> None:
    """A field called `gstin` labelled "Gstin" reads as a typo to an accountant
    who writes GSTIN twenty times a day."""
    ops = setup_plan(
        capability_ref="connector.gstn.verify_gstin",
        input_schema={"properties": {"gstin": {}, "party_pan": {}, "bill_number": {}}},
    )
    labels = {op["name"]: op["label"] for op in ops if op["op"] == "declare_workflow_input"}
    assert labels == {"gstin": "GSTIN", "party_pan": "Party PAN", "bill_number": "Bill number"}
