"""logic.condition.evaluate — the ONE condition capability (map.v1 D5).

The operator is an INPUT PARAM, not a capability per comparison. Boolean
composition (and/or/not) is NOT here either — it lives in the `when` tree that
consumes this capability's ``passed`` output. Pure computation: connection=none,
no side effects, runs under the native executor like any other capability.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel
from repkate_contracts import CapabilityIntent

from ...base import action

Operator = Literal[
    "equals",
    "not_equals",
    "contains",
    "not_contains",
    "greater_than",
    "less_than",
    "greater_than_or_equal",
    "less_than_or_equal",
    "matches_regex",
]


class ConditionIn(BaseModel):
    left: Any = None
    operator: Operator
    right: Any = None


class ConditionOut(BaseModel):
    passed: bool


class ConditionConnector:
    category = "logic"
    name = "condition"
    connection = "none"
    runner = "native"

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Evaluate one deterministic boolean comparison for workflow routing.",
            use_for=["Compare two values and produce a true or false routing result"],
            not_for=["Transform or calculate a new value", "Ask a human", "Call an API"],
        ),
        tags=["condition", "comparison", "branch", "routing"],
    )
    async def evaluate(self, params: ConditionIn, ctx: Any) -> ConditionOut:
        return ConditionOut(passed=_evaluate(params.left, params.operator, params.right))


def _evaluate(left: Any, operator: Operator, right: Any) -> bool:
    if operator == "equals":
        return bool(left == right)
    if operator == "not_equals":
        return bool(left != right)
    if operator == "contains":
        return _contains(left, right)
    if operator == "not_contains":
        return not _contains(left, right)
    if operator == "matches_regex":
        return re.search(str(right), str(left)) is not None
    return _compare(left, operator, right)


def _contains(left: Any, right: Any) -> bool:
    if isinstance(left, str):
        return str(right) in left
    if isinstance(left, list | dict):
        return right in left
    raise ValueError(f"contains needs a string/list/object left side, got {type(left).__name__}")


def _compare(left: Any, operator: Operator, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        raise ValueError(f"{operator} does not compare booleans")
    if not isinstance(left, int | float) or not isinstance(right, int | float):
        raise ValueError(f"{operator} needs numeric operands")
    if operator == "greater_than":
        return left > right
    if operator == "less_than":
        return left < right
    if operator == "greater_than_or_equal":
        return left >= right
    return left <= right
