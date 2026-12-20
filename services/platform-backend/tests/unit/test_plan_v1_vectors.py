"""The Python half of the plan.v1 contract, proved against the SAME fixtures the
Java engine reads.

There is no shared code between the compiler (Python, at publish) and the
executor (Java, at run) — repkate-core is gone. So the only thing stopping the
two from quietly disagreeing about whether `70` equals `70.0`, or what a
reference to a step that never ran means, is that both read
``plan-v1-vectors``. The Java side already does. This is the Python side.

A disagreement here does not crash anything: it makes a live workflow take the
wrong branch, silently.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.mapping.condition import (
    ConditionSyntaxError,
    ConditionTypeError,
    evaluate_condition,
    parse_condition,
)
from repkate_backend.modules.workflow_service.mapping.resolver import resolve_value

#: Owned by the engine repo — deliberately read in place rather than copied, so
#: the two implementations cannot drift apart by editing one copy.
_VECTORS = Path(
    "../repkate-workflow-execution-engine/src/test/resources/plan-v1-vectors"
)

pytestmark = pytest.mark.skipif(
    not _VECTORS.is_dir(), reason="engine repo not checked out beside the backend"
)


def _cases(filename: str) -> list[dict[str, Any]]:
    return json.loads((_VECTORS / filename).read_text())["cases"]


def _ids(cases: list[dict[str, Any]]) -> list[str]:
    return [case["name"] for case in cases]


_CONDITIONS = _cases("conditions.json") if _VECTORS.is_dir() else []
_TOKENS = _cases("tokens.json") if _VECTORS.is_dir() else []


@pytest.mark.parametrize("case", _CONDITIONS, ids=_ids(_CONDITIONS))
def test_comparison_semantics_match_the_engine(case: dict[str, Any]) -> None:
    """left <operator> right — numeric coercion, type strictness, null handling."""
    # Unary operators (is_true, is_empty, …) carry `right: null` in the fixture
    # as a placeholder; passing it through is a syntax error, not a mismatch.
    raw = {"left": case["left"], "operator": case["operator"]}
    if case.get("right") is not None:
        raw["right"] = case["right"]

    if case.get("error"):
        with pytest.raises((ConditionTypeError, ConditionSyntaxError, TypeError, ValueError)):
            evaluate_condition(parse_condition(raw), {})
        return

    condition = parse_condition(raw)
    assert evaluate_condition(condition, {}) is case["passed"]


#: Known divergences, recorded rather than hidden. The engine is LENIENT here and
#: Python is STRICT — it raises where the engine substitutes empty/null, and it
#: rejects a ref written without the `$.` prefix. Python is used for validation
#: and preview, the engine for the actual run, so today this shows up as a
#: preview refusing a workflow that would in fact run. Reconcile in ONE
#: direction, then delete this list; xfail(strict) turns the fix into a green
#: test rather than a silent pass.
_ENGINE_IS_LENIENT = {
    "a missing reference interpolates to empty, never to the text null",
    "a missing whole-value reference resolves to null",
    "a ref without the $. prefix works the same",
}


@pytest.mark.parametrize("case", _TOKENS, ids=_ids(_TOKENS))
def test_token_resolution_matches_the_engine(case: dict[str, Any], request: Any) -> None:
    """(state, input map) -> resolved input. Whole-value tokens keep their type;
    interpolation produces a string."""
    if case["name"] in _ENGINE_IS_LENIENT:
        request.node.add_marker(
            pytest.mark.xfail(strict=True, reason="engine is lenient, Python is strict")
        )
    resolved = {
        key: resolve_value(value, case["state"]) for key, value in case["input"].items()
    }
    assert resolved == case["resolved"]
