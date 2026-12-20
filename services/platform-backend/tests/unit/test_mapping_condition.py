"""Condition expressions: and/or/not grammar, operator vocabulary, evaluation.

The shape here exists because of a real crash: asked to gate a step on "more
than 5 unread", the model had two half-capable mechanisms (a `when` tree that
only did `equals`, and a condition step with operators but no and/or) and
invented a third thing, which the composer then could not build.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.mapping.condition import (
    OPERATORS,
    UNARY,
    Compare,
    CondAnd,
    ConditionSyntaxError,
    ConditionTypeError,
    CondNot,
    CondOr,
    condition_refs,
    evaluate_condition,
    parse_condition,
)

STATE: dict[str, Any] = {
    "inputs": {"threshold": 5},
    "steps": {
        "read": {
            "output": {
                "from": "ceo@corp.com",
                "subject": "URGENT: budget",
                "unread": True,
                "count": 12,
                "labels": ["inbox", "important"],
                "note": None,
            }
        }
    },
}


def _ref(path: str) -> str:
    return "{{$." + path + "}}"


# ── grammar ──────────────────────────────────────────────────────────────────


def test_parses_a_nested_and_or_not_tree() -> None:
    parsed = parse_condition(
        {
            "and": [
                {"left": _ref("steps.read.output.from"), "operator": "equals", "right": "x"},
                {"or": [{"left": _ref("steps.read.output.unread"), "operator": "is_true"}]},
                {
                    "not": {
                        "left": _ref("steps.read.output.count"),
                        "operator": "equals",
                        "right": 0,
                    }
                },
            ]
        }
    )
    assert isinstance(parsed, CondAnd)
    assert isinstance(parsed.children[1], CondOr)
    assert isinstance(parsed.children[2], CondNot)
    assert isinstance(parsed.children[0], Compare)


def test_unary_operators_take_no_right() -> None:
    parsed = parse_condition({"left": _ref("steps.read.output.unread"), "operator": "is_true"})
    assert isinstance(parsed, Compare)
    assert parsed.right is None


def test_condition_refs_finds_every_reference() -> None:
    parsed = parse_condition(
        {
            "and": [
                {
                    "left": _ref("steps.read.output.count"),
                    "operator": "greater_than",
                    "right": _ref("inputs.threshold"),
                },
                {"not": {"left": _ref("steps.read.output.from"), "operator": "is_empty"}},
            ]
        }
    )
    assert [ref.raw for ref in condition_refs(parsed)] == [
        "steps.read.output.count",
        "inputs.threshold",
        "steps.read.output.from",
    ]


@pytest.mark.parametrize(
    "bad,match",
    [
        ({"left": "a", "operator": "gt", "right": 1}, "unknown operator"),
        ({"left": "a", "operator": "GREATER_THAN", "right": 1}, "unknown operator"),
        ({"left": "a", "operator": "is_true", "right": True}, "takes only `left`"),
        ({"left": "a", "operator": "equals"}, "needs `right`"),
        ({"operator": "equals", "right": 1}, "needs `left`"),
        ({"and": []}, "non-empty"),
        ({"and": [{"left": "a", "operator": "is_true"}], "or": []}, "mixes"),
        ({"left": "a", "operator": "equals", "right": 1, "extra": 2}, "unexpected keys"),
        ({"and": [{"left": "a", "operator": "is_true"}], "junk": 1}, "unexpected keys"),
        ("not an object", "must be an object"),
    ],
)
def test_grammar_misuse_fails_loud(bad: Any, match: str) -> None:
    with pytest.raises(ConditionSyntaxError, match=match):
        parse_condition(bad)


def test_every_operator_is_reachable_and_arity_is_consistent() -> None:
    """UNARY is derived from OPERATORS, so they can never disagree."""
    assert {name for name, (arity, _) in OPERATORS.items() if arity == 1} == UNARY
    assert "greater_than" in OPERATORS and "gt" not in OPERATORS


# ── evaluation ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "condition,expected",
    [
        (
            {"left": _ref("steps.read.output.from"), "operator": "equals", "right": "ceo@corp.com"},
            True,
        ),
        (
            {
                "left": _ref("steps.read.output.from"),
                "operator": "not_equals",
                "right": "ceo@corp.com",
            },
            False,
        ),
        (
            {"left": _ref("steps.read.output.subject"), "operator": "contains", "right": "URGENT"},
            True,
        ),
        (
            {
                "left": _ref("steps.read.output.labels"),
                "operator": "contains",
                "right": "important",
            },
            True,
        ),
        (
            {
                "left": _ref("steps.read.output.subject"),
                "operator": "starts_with",
                "right": "URGENT",
            },
            True,
        ),
        ({"left": _ref("steps.read.output.unread"), "operator": "is_true"}, True),
        ({"left": _ref("steps.read.output.unread"), "operator": "is_false"}, False),
        (
            {
                "left": _ref("steps.read.output.count"),
                "operator": "greater_than",
                "right": _ref("inputs.threshold"),
            },
            True,
        ),
        ({"left": _ref("steps.read.output.count"), "operator": "less_than", "right": 5}, False),
        ({"left": _ref("steps.read.output.note"), "operator": "is_empty"}, True),
        ({"left": _ref("steps.read.output.labels"), "operator": "is_not_empty"}, True),
        ({"left": _ref("steps.read.output.ghost"), "operator": "not_exists"}, True),
        ({"left": _ref("steps.read.output.from"), "operator": "exists"}, True),
        (
            {"left": _ref("steps.read.output.subject"), "operator": "matches", "right": "^URGENT"},
            True,
        ),
    ],
)
def test_operators_evaluate(condition: dict[str, Any], expected: bool) -> None:
    assert evaluate_condition(parse_condition(condition), STATE) is expected


def test_the_crash_case_now_expresses_and_evaluates() -> None:
    """ "only notify if from the CEO and (unread or urgent), and not spam" —
    the shape that previously had no valid representation at all."""
    condition = parse_condition(
        {
            "and": [
                {
                    "left": _ref("steps.read.output.from"),
                    "operator": "equals",
                    "right": "ceo@corp.com",
                },
                {
                    "or": [
                        {"left": _ref("steps.read.output.unread"), "operator": "is_true"},
                        {
                            "left": _ref("steps.read.output.subject"),
                            "operator": "contains",
                            "right": "URGENT",
                        },
                    ]
                },
                {
                    "not": {
                        "left": _ref("steps.read.output.labels"),
                        "operator": "contains",
                        "right": "spam",
                    }
                },
            ]
        }
    )
    assert evaluate_condition(condition, STATE) is True


def test_and_or_short_circuit_semantics() -> None:
    false_leaf = {"left": _ref("steps.read.output.count"), "operator": "equals", "right": 0}
    true_leaf = {"left": _ref("steps.read.output.unread"), "operator": "is_true"}
    assert evaluate_condition(parse_condition({"and": [true_leaf, false_leaf]}), STATE) is False
    assert evaluate_condition(parse_condition({"or": [false_leaf, true_leaf]}), STATE) is True
    assert evaluate_condition(parse_condition({"not": false_leaf}), STATE) is True


# ── strict types ─────────────────────────────────────────────────────────────


def test_strict_types_rejects_a_text_number_comparison() -> None:
    """`"10" > "9"` is False as text and True as numbers. Guessing silently is
    how a threshold quietly stops firing."""
    state = {"inputs": {}, "steps": {"read": {"output": {"count": "10"}}}}
    condition = parse_condition(
        {"left": _ref("steps.read.output.count"), "operator": "greater_than", "right": 9}
    )

    with pytest.raises(ConditionTypeError, match="needs a number"):
        evaluate_condition(condition, state, strict_types=True)

    assert evaluate_condition(condition, state, strict_types=False) is True


def test_a_boolean_is_never_treated_as_a_magnitude() -> None:
    state = {"inputs": {}, "steps": {"read": {"output": {"flag": True}}}}
    condition = parse_condition(
        {"left": _ref("steps.read.output.flag"), "operator": "greater_than", "right": 0}
    )
    with pytest.raises(ConditionTypeError, match="boolean"):
        evaluate_condition(condition, state, strict_types=False)


def test_literals_work_on_both_sides() -> None:
    """Neither operand has to be a reference."""
    assert (
        evaluate_condition(
            parse_condition({"left": "abc", "operator": "contains", "right": "b"}), STATE
        )
        is True
    )
