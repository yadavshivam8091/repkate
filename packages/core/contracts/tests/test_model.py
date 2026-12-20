"""Mapping value classification + when trees + guard implication."""

from __future__ import annotations

import pytest
from repkate_contracts.mapping.model import (
    Coalesce,
    MappingSyntaxError,
    Ref,
    Template,
    WhenAll,
    WhenLeaf,
    WhenSyntaxError,
    classify,
    implies,
    parse_when,
    validate_output_values,
    when_leaves,
)


def test_literals_classify_as_none() -> None:
    for value in ["text", 7, 3.5, True, None, ["a"], {"plain": "dict"}]:
        assert classify(value) is None


def test_ref_template_coalesce() -> None:
    """A token alone is a whole-value ref; beside text it interpolates."""
    assert isinstance(classify("{{$.steps.a.output.x}}"), Ref)

    template = classify("Hi {{$.inputs.name}}")
    assert isinstance(template, Template)
    assert [ref.raw for ref in template.vars.values()] == ["inputs.name"]

    coalesce = classify({"$coalesce": ["{{$.steps.a.output.x}}", "{{$.steps.b.output.x}}"]})
    assert isinstance(coalesce, Coalesce)


def test_published_outputs_require_explicit_mapping_objects() -> None:
    validate_output_values({"result": "{{$.steps.a.output.x}}"})

    with pytest.raises(MappingSyntaxError, match="published output 'result'"):
        validate_output_values({"result": "steps.a.output.x"})


@pytest.mark.parametrize(
    "bad",
    [
        {"$coalesce": ["{{$.steps.a.output.x}}"]},  # needs >= 2
        {"$coalesce": ["{{$.steps.a.output.x}}", "literal"]},  # items must be refs
        {"$coalesce": "{{$.steps.a.output.x}}"},  # must be a list
        # interpolated, so not a whole value — coalescing needs real values
        {"$coalesce": ["{{$.steps.a.output.x}}", "{{$.steps.b.output.x}} trailing"]},
    ],
)
def test_reserved_key_misuse_fails_loud(bad: dict[str, object]) -> None:
    with pytest.raises(MappingSyntaxError):
        classify(bad)


@pytest.mark.parametrize(
    "bad",
    [
        "{{name}}",  # bare placeholder, no path — the likely authoring slip
        "Hi {{name}}",
        "{{}}",
        "{{$.}}",  # marker with no path
        "{{ broken",  # opened and never closed
    ],
)
def test_a_brace_token_that_is_not_a_reference_fails_loud(bad: str) -> None:
    """Silently shipping `{{name}}` as literal text is how a placeholder ends up
    in someone's Slack message instead of the value it stood for."""
    with pytest.raises(MappingSyntaxError):
        classify(bad)


def test_parse_when_nested_tree() -> None:
    when = parse_when(
        {
            "all": [
                {"ref": "steps.a.output.passed", "equals": True},
                {"not": {"ref": "steps.b.output.passed", "equals": True}},
            ]
        }
    )
    assert isinstance(when, WhenAll)
    assert len(when_leaves(when)) == 2


@pytest.mark.parametrize(
    "bad",
    [
        "steps.a.output.passed == true",  # never expression strings
        {"ref": "steps.a.output.passed"},  # missing equals
        {"all": []},
        {"any": "x"},
        {"ref": "steps.a.output.passed", "equals": {"obj": 1}},  # non-scalar equals
    ],
)
def test_when_syntax_fails_loud(bad: object) -> None:
    with pytest.raises(WhenSyntaxError):
        parse_when(bad)


def test_guard_implication() -> None:
    a = parse_when({"ref": "steps.a.output.passed", "equals": True})
    b = parse_when({"ref": "steps.b.output.passed", "equals": True})
    a_and_b = parse_when(
        {
            "all": [
                {"ref": "steps.a.output.passed", "equals": True},
                {"ref": "steps.b.output.passed", "equals": True},
            ]
        }
    )
    assert implies(a, None)  # anything implies "no guard"
    assert implies(a, a)
    assert implies(a_and_b, a)  # conjunction implies its conjunct
    assert not implies(a, a_and_b)
    assert not implies(None, a)  # unguarded consumer can't prove a guarded producer ran
    assert not implies(a, b)
    assert isinstance(a, WhenLeaf)
