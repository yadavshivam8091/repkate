"""Resolver: whole-value, templates, coalesce, when, fail-loud, redaction."""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.mapping.model import parse_when
from repkate_backend.modules.workflow_service.mapping.paths import parse
from repkate_backend.modules.workflow_service.mapping.resolver import (
    MissingRefError,
    TemplateValueError,
    redacted,
    resolve_params,
    resolve_ref,
    resolve_value,
    resolve_when,
)

STATE: dict[str, Any] = {
    "inputs": {"period": "2026-06", "notify": True},
    "steps": {
        "read_email": {
            "output": {
                "subject": "GST notice",
                "body": "deadline is near",
                "count": 3,
                "score": 4.5,
                "messages": [{"id": "m1"}, {"id": "m2"}],
                "maybe": None,
            }
        },
        "check": {"output": {"passed": True}},
    },
}


def test_whole_value_ref_keeps_native_type() -> None:
    assert resolve_value("{{$.inputs.notify}}", STATE) is True
    assert resolve_value("{{$.steps.read_email.output.count}}", STATE) == 3
    messages = resolve_value("{{$.steps.read_email.output.messages}}", STATE)
    assert messages == [{"id": "m1"}, {"id": "m2"}]


def test_ref_result_is_a_copy_not_an_alias() -> None:
    messages = resolve_value("{{$.steps.read_email.output.messages}}", STATE)
    messages[0]["id"] = "mutated"
    assert STATE["steps"]["read_email"]["output"]["messages"][0]["id"] == "m1"


def test_array_indexing() -> None:
    assert resolve_value("{{$.steps.read_email.output.messages[1].id}}", STATE) == "m2"


def test_template_interpolation_stringifies_scalars() -> None:
    value = resolve_value(
        "{{$.steps.read_email.output.subject}}: {{$.steps.read_email.output.count}} msgs, "
        "notify={{$.inputs.notify}}, score {{$.steps.read_email.output.score}}",
        STATE,
    )
    assert value == "GST notice: 3 msgs, notify=true, score 4.5"


def test_template_never_resubstitutes_resolved_text() -> None:
    """A resolved value that happens to look like a placeholder stays literal."""
    state = {"inputs": {"a": "{{b}}", "b": "secret"}, "steps": {}}

    value = resolve_value("{{$.inputs.a}} {{$.inputs.b}}", state)

    assert value == "{{b}} secret"


def test_a_lone_token_keeps_the_list_but_interpolating_one_refuses() -> None:
    """The whole-value/interpolation split: alone, a projection stays a list;
    embedded in text there is no honest way to render a list of objects."""
    assert resolve_value("{{$.steps.read_email.output.messages}}", STATE) == [
        {"id": "m1"},
        {"id": "m2"},
    ]

    with pytest.raises(TemplateValueError):
        resolve_value("msgs: {{$.steps.read_email.output.messages}}", STATE)


def test_missing_path_fails_loud_but_null_is_a_value() -> None:
    with pytest.raises(MissingRefError):
        resolve_ref(parse("steps.read_email.output.nope"), STATE)
    with pytest.raises(MissingRefError):
        resolve_ref(parse("steps.ghost.output.x"), STATE)
    with pytest.raises(MissingRefError):
        resolve_ref(parse("steps.read_email.output.messages[9]"), STATE)
    assert resolve_ref(parse("steps.read_email.output.maybe"), STATE) is None


def test_coalesce_first_available() -> None:
    value = resolve_value(
        {
            "$coalesce": [
                "{{$.steps.ghost.output.ts}}",
                "{{$.steps.check.output.passed}}",
            ]
        },
        STATE,
    )
    assert value is True
    with pytest.raises(MissingRefError):
        resolve_value(
            {"$coalesce": ["{{$.steps.ghost.output.a}}", "{{$.steps.ghost.output.b}}"]},
            STATE,
        )


def test_resolve_params_recurses_containers() -> None:
    params = resolve_params(
        {
            "channel": "ops",
            "payload": {"subject": "{{$.steps.read_email.output.subject}}"},
            "items": ["{{$.inputs.period}}", "literal"],
        },
        STATE,
    )
    assert params == {
        "channel": "ops",
        "payload": {"subject": "GST notice"},
        "items": ["2026-06", "literal"],
    }


def test_resolve_when_trees() -> None:
    assert resolve_when(parse_when({"ref": "steps.check.output.passed", "equals": True}), STATE)
    assert not resolve_when(
        parse_when({"not": {"ref": "steps.check.output.passed", "equals": True}}), STATE
    )
    assert resolve_when(
        parse_when(
            {
                "any": [
                    {"ref": "steps.check.output.passed", "equals": False},
                    {"ref": "inputs.notify", "equals": True},
                ]
            }
        ),
        STATE,
    )
    with pytest.raises(MissingRefError):
        resolve_when(parse_when({"ref": "steps.ghost.output.passed", "equals": True}), STATE)


def test_redacted_never_contains_resolved_values() -> None:
    safe = redacted(
        {
            "channel": "ops",
            "message": "s: {{$.steps.read_email.output.subject}}",
            "file": "{{$.steps.read_email.output.subject}}",
        }
    )
    assert safe == {
        "channel": "ops",
        "message": "s: «steps.read_email.output.subject»",
        "file": "«steps.read_email.output.subject»",
    }
