"""Condition expressions (D5) — the authored input of `logic.condition.evaluate`.

Distinct from the `when` tree in `model.py`: `when` is the EXECUTION guard that
`lowering.py` generates (its leaves are always "did step X pass"), while this is
what a person or an LLM actually writes:

    {"and": [
        {"left": "{{$.steps.read.output.from}}", "operator": "equals",
         "right": "ceo@corp.com"},
        {"or": [
            {"left": "{{$.steps.read.output.unread}}", "operator": "is_true"},
            {"left": "{{$.steps.read.output.subject}}", "operator": "contains",
             "right": "URGENT"}
        ]}
    ]}

Design notes, each paid for by an observed failure:

* `and`/`or`/`not` rather than `all`/`any` — the words every model has already
  seen a million times, in a context where a wrong guess is silent.
* Operators are plain words (`greater_than`, not `gt`): abbreviations invite a
  model to invent the spelled-out form, and a typo'd operator is a hard error
  here rather than a condition that quietly never matches.
* The operand TYPE is not written down. It comes from the catalog schema of
  whatever `left` resolves to, because asking the author to declare it just adds
  a second thing that can disagree with the first.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .model import Ref, classify

#: operator -> (operand count, JSON Schema types it is meaningful for).
#: An empty type set means "any type" (presence/equality checks).
OPERATORS: dict[str, tuple[int, frozenset[str]]] = {
    "equals": (2, frozenset()),
    "not_equals": (2, frozenset()),
    "contains": (2, frozenset({"string", "array"})),
    "not_contains": (2, frozenset({"string", "array"})),
    "starts_with": (2, frozenset({"string"})),
    "ends_with": (2, frozenset({"string"})),
    "matches": (2, frozenset({"string"})),
    "greater_than": (2, frozenset({"number", "integer"})),
    "greater_or_equal": (2, frozenset({"number", "integer"})),
    "less_than": (2, frozenset({"number", "integer"})),
    "less_or_equal": (2, frozenset({"number", "integer"})),
    "before": (2, frozenset({"string"})),
    "after": (2, frozenset({"string"})),
    "is_true": (1, frozenset({"boolean"})),
    "is_false": (1, frozenset({"boolean"})),
    "is_empty": (1, frozenset()),
    "is_not_empty": (1, frozenset()),
    "exists": (1, frozenset()),
    "not_exists": (1, frozenset()),
}

#: Operators taking only a `left` — `right` on these is a mistake, not spare data.
UNARY = frozenset(name for name, (arity, _) in OPERATORS.items() if arity == 1)


class ConditionSyntaxError(ValueError):
    """A condition does not match the grammar."""


@dataclass(frozen=True)
class Compare:
    """One comparison. `right` is None exactly when the operator is unary."""

    left: Any
    operator: str
    right: Any = None


@dataclass(frozen=True)
class CondAnd:
    children: tuple[Condition, ...]


@dataclass(frozen=True)
class CondOr:
    children: tuple[Condition, ...]


@dataclass(frozen=True)
class CondNot:
    child: Condition


Condition = Compare | CondAnd | CondOr | CondNot

_COMPOSITES = ("and", "or", "not")


def parse_condition(data: Any) -> Condition:
    """Parse a condition tree; loud on anything outside the grammar."""
    if not isinstance(data, dict):
        raise ConditionSyntaxError(f"condition must be an object, got {type(data).__name__}")
    present = [key for key in _COMPOSITES if key in data]
    if len(present) > 1:
        raise ConditionSyntaxError(f"condition mixes {present}; use one of and/or/not")

    if present:
        key = present[0]
        if set(data) != {key}:
            extra = sorted(set(data) - {key})
            raise ConditionSyntaxError(f"{key!r} condition has unexpected keys {extra}")
        if key == "not":
            return CondNot(parse_condition(data["not"]))
        children = data[key]
        if not isinstance(children, list) or not children:
            raise ConditionSyntaxError(f"{key!r} must be a non-empty list of conditions")
        parsed = tuple(parse_condition(child) for child in children)
        return CondAnd(parsed) if key == "and" else CondOr(parsed)

    return _parse_compare(data)


def _parse_compare(data: dict[str, Any]) -> Compare:
    allowed = {"left", "operator", "right"}
    if unexpected := sorted(set(data) - allowed):
        raise ConditionSyntaxError(
            f"comparison has unexpected keys {unexpected}; expected left/operator/right "
            "(or an and/or/not group)"
        )
    if "left" not in data or "operator" not in data:
        raise ConditionSyntaxError("comparison needs `left` and `operator`")

    operator = data["operator"]
    if not isinstance(operator, str) or operator not in OPERATORS:
        raise ConditionSyntaxError(
            f"unknown operator {operator!r}; expected one of {sorted(OPERATORS)}"
        )
    unary = operator in UNARY
    if unary and "right" in data:
        raise ConditionSyntaxError(
            f"{operator!r} takes only `left`; drop `right` or pick a comparison that uses it"
        )
    if not unary and "right" not in data:
        raise ConditionSyntaxError(
            f"{operator!r} needs `right`; use a check like "
            f"{sorted(UNARY)[:3]} if there is nothing to compare against"
        )
    return Compare(
        left=data["left"], operator=operator, right=data.get("right") if not unary else None
    )


def condition_refs(condition: Condition) -> list[Ref]:
    """Every reference the condition reads, so paths and types can be checked."""
    if isinstance(condition, Compare):
        found: list[Ref] = []
        for operand in (condition.left, condition.right):
            node = classify(operand)
            if isinstance(node, Ref):
                found.append(node)
        return found
    if isinstance(condition, CondNot):
        return condition_refs(condition.child)
    return [ref for child in condition.children for ref in condition_refs(child)]


def condition_operators(condition: Condition) -> list[Compare]:
    """Every comparison in the tree, for operand-type checking against a schema."""
    if isinstance(condition, Compare):
        return [condition]
    if isinstance(condition, CondNot):
        return condition_operators(condition.child)
    return [cmp for child in condition.children for cmp in condition_operators(child)]


# --- evaluation -------------------------------------------------------------
# Shared so compose-time checks and the runtime can never disagree about what a
# condition means — the same reason `lowering` is shared.


class ConditionTypeError(TypeError):
    """An operand is the wrong type for its operator (strict types only)."""


def evaluate_condition(
    condition: Condition, state: Any, *, strict_types: bool = True
) -> bool:
    """Evaluate against run state. `strict_types` decides whether a mismatch is
    an error or a coercion — `"10" > "9"` is False as text and True as numbers,
    and silently picking one is how a workflow does the wrong thing forever."""
    from .resolver import resolve_value  # local: resolver imports model, not us

    if isinstance(condition, CondAnd):
        return all(
            evaluate_condition(c, state, strict_types=strict_types) for c in condition.children
        )
    if isinstance(condition, CondOr):
        return any(
            evaluate_condition(c, state, strict_types=strict_types) for c in condition.children
        )
    if isinstance(condition, CondNot):
        return not evaluate_condition(condition.child, state, strict_types=strict_types)

    operator = condition.operator
    try:
        left = resolve_value(condition.left, state)
    except LookupError:
        # A path that does not exist is exactly what these two ask about.
        if operator in ("exists", "not_exists"):
            return operator == "not_exists"
        raise
    if operator in ("exists", "not_exists"):
        return (left is not None) == (operator == "exists")
    if operator == "is_empty":
        return _is_empty(left)
    if operator == "is_not_empty":
        return not _is_empty(left)
    if operator in ("is_true", "is_false"):
        value = _as_bool(left, operator, strict_types)
        return value is (operator == "is_true")

    right = resolve_value(condition.right, state)
    if operator == "equals":
        return left == right
    if operator == "not_equals":
        return left != right
    if operator in ("contains", "not_contains"):
        hit = _contains(left, right)
        return hit if operator == "contains" else not hit
    if operator == "starts_with":
        return _as_text(left, operator, strict_types).startswith(
            _as_text(right, operator, strict_types)
        )
    if operator == "ends_with":
        return _as_text(left, operator, strict_types).endswith(
            _as_text(right, operator, strict_types)
        )
    if operator == "matches":
        import re

        pattern = _as_text(right, operator, strict_types)
        return re.search(pattern, _as_text(left, operator, strict_types)) is not None
    if operator in ("before", "after"):
        a = _as_text(left, operator, strict_types)
        b = _as_text(right, operator, strict_types)
        return a < b if operator == "before" else a > b

    a = _as_number(left, operator, strict_types)
    b = _as_number(right, operator, strict_types)
    return {
        "greater_than": a > b,
        "greater_or_equal": a >= b,
        "less_than": a < b,
        "less_or_equal": a <= b,
    }[operator]


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _contains(haystack: Any, needle: Any) -> bool:
    if isinstance(haystack, str):
        return str(needle) in haystack
    if isinstance(haystack, list | tuple | dict):
        return needle in haystack
    raise ConditionTypeError(
        f"contains needs a string or list on the left, got {type(haystack).__name__}"
    )


def _as_text(value: Any, operator: str, strict: bool) -> str:
    if isinstance(value, str):
        return value
    if strict:
        raise ConditionTypeError(
            f"{operator!r} needs text, got {type(value).__name__}: {value!r}"
        )
    return "" if value is None else str(value)


def _as_number(value: Any, operator: str, strict: bool) -> float:
    if isinstance(value, bool):  # bool is an int in Python; never a magnitude here
        raise ConditionTypeError(f"{operator!r} needs a number, got a boolean")
    if isinstance(value, int | float):
        return float(value)
    if strict:
        raise ConditionTypeError(
            f"{operator!r} needs a number, got {type(value).__name__}: {value!r}"
        )
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ConditionTypeError(f"{operator!r} cannot read {value!r} as a number") from exc


def _as_bool(value: Any, operator: str, strict: bool) -> bool:
    if isinstance(value, bool):
        return value
    if strict:
        raise ConditionTypeError(
            f"{operator!r} needs a boolean, got {type(value).__name__}: {value!r}"
        )
    return bool(value)
