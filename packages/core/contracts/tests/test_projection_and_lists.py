"""`[]` projection and list interpolation.

The email-digest case: gmail returns a list of message objects, Slack wants a
string. Before this, that needed a transform step whose untyped output could not
be assigned to a string field — so it was unbuildable.
"""

from __future__ import annotations

import pytest
from repkate_contracts.mapping import (
    CapabilitySchemas,
    OpSpec,
    TemplateValueError,
    parse,
    resolve_value,
    validate_ops,
)
from repkate_contracts.mapping.paths import PROJECT, RefSyntaxError

MESSAGES = [
    {"subject": "Invoice due", "from_email": "a@b.com"},
    {"subject": "Standup notes", "from_email": "c@d.com"},
]
STATE = {"inputs": {}, "steps": {"read": {"output": {"messages": MESSAGES}}}}


def _template(ref: str) -> str:
    """Interpolated (not whole-value), so list rendering rules apply."""
    return "Digest:\n{{$." + ref + "}}"


# ── grammar ──────────────────────────────────────────────────────────────────

def test_projection_parses_as_its_own_segment() -> None:
    path = parse("steps.read.output.messages[].subject")
    assert path.segments == ("messages", PROJECT, "subject")
    assert path.projects is True


def test_indexing_is_unchanged_and_does_not_project() -> None:
    path = parse("steps.read.output.messages[0].subject")
    assert path.segments == ("messages", 0, "subject")
    assert path.projects is False


def test_a_non_numeric_index_is_still_rejected() -> None:
    with pytest.raises(RefSyntaxError):
        parse("steps.read.output.messages[x]")


# ── resolution ───────────────────────────────────────────────────────────────

def test_projection_returns_the_field_from_every_element() -> None:
    resolved = resolve_value("{{$.steps.read.output.messages[].subject}}", STATE)
    assert resolved == ["Invoice due", "Standup notes"]


def test_a_list_of_scalars_interpolates_as_a_bullet_list() -> None:
    assert resolve_value(_template("steps.read.output.messages[].subject"), STATE) == (
        "Digest:\n- Invoice due\n- Standup notes"
    )


def test_a_list_of_objects_still_refuses_to_interpolate() -> None:
    """Guessing here is how `[object Object]` reaches a Slack channel."""
    with pytest.raises(TemplateValueError, match="list of objects"):
        resolve_value(_template("steps.read.output.messages"), STATE)


def test_projecting_a_non_list_is_a_missing_ref() -> None:
    state = {"inputs": {}, "steps": {"read": {"output": {"messages": {"not": "a list"}}}}}
    with pytest.raises(LookupError):
        resolve_value("{{$.steps.read.output.messages[].subject}}", state)


# ── validation agrees with the runtime ───────────────────────────────────────

READ = CapabilitySchemas(
    output_schema={
        "type": "object",
        "properties": {"messages": {"type": "array", "items": {"$ref": "#/$defs/Email"}}},
        "$defs": {
            "Email": {
                "type": "object",
                "properties": {"subject": {"type": "string"}, "from_email": {"type": "string"}},
            }
        },
    }
)
SEND = CapabilitySchemas(
    input_schema={"type": "object", "properties": {"message": {"type": "string"}}}
)
CATALOG = {"read": READ, "send": SEND}


def _ops(message: dict) -> list[OpSpec]:
    return [
        OpSpec(op_id="read", capability_ref="read"),
        OpSpec(op_id="send", capability_ref="send", params={"message": message}),
    ]


def test_projected_scalars_pass_validation() -> None:
    errors = validate_ops(_ops(_template("steps.read.output.messages[].subject")), catalog=CATALOG)
    assert errors == []


def test_a_list_of_objects_fails_at_validation_not_at_runtime() -> None:
    """The whole point: this used to validate and then die mid-run."""
    errors = validate_ops(_ops(_template("steps.read.output.messages")), catalog=CATALOG)
    assert [e.code for e in errors] == ["type_mismatch"]
    assert "list of objects" in errors[0].message
    assert "messages[].<field>" in errors[0].message


def test_validation_and_runtime_agree_on_every_case() -> None:
    """Neither side may accept what the other rejects."""
    for ref in (
        "steps.read.output.messages[].subject",  # list of scalars — both allow
        "steps.read.output.messages",            # list of objects — both reject
    ):
        template = _template(ref)
        validation_ok = not validate_ops(_ops(template), catalog=CATALOG)
        try:
            resolve_value(template, STATE)
            runtime_ok = True
        except TemplateValueError:
            runtime_ok = False
        assert validation_ok == runtime_ok, ref
