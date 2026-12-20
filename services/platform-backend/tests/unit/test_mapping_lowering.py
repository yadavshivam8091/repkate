"""pointers→when lowering: the walkthrough if/else, rejoin, nesting and misuse.

The guards produced here are what the executor already consumed under `routes`,
so these tests are also the evidence that swapping to pointers changed how a
guard is derived and not what actually runs.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.mapping.lowering import RouteError, lower_pointers


def _steps(*items: dict[str, Any]) -> list[dict[str, Any]]:
    return list(items)


def _passed(step_id: str, value: bool) -> dict[str, Any]:
    return {"ref": f"steps.{step_id}.output.passed", "equals": value}


def test_walkthrough_if_else() -> None:
    guards = lower_pointers(
        _steps(
            {"id": "read_email", "next": "check"},
            {"id": "check", "then": "notify_slack", "else": "notify_wa"},
            {"id": "notify_slack"},
            {"id": "notify_wa"},
        )
    )
    assert guards["read_email"] is None
    assert guards["check"] is None
    assert guards["notify_slack"] == _passed("check", True)
    assert guards["notify_wa"] == _passed("check", False)


def test_next_carries_the_guard_through_unchanged() -> None:
    """A plain sequence adds nothing — a step after a branch stays inside it."""
    guards = lower_pointers(
        _steps(
            {"id": "check", "then": "a", "else": "b"},
            {"id": "a", "next": "a2"},
            {"id": "a2"},
            {"id": "b"},
        )
    )
    assert guards["a"] == _passed("check", True)
    assert guards["a2"] == _passed("check", True)


def test_rejoin_ors_the_arms_together() -> None:
    """Both arms meet again at `record`, which must run either way.

    This is the case v1 could not express: `lower_routes` rejected a step that
    two routes reached ("routed once"), so a rejoin had to be left unrouted and
    was silently unguarded. Here it is stated, and provably reachable from both.
    """
    guards = lower_pointers(
        _steps(
            {"id": "check", "then": "slack", "else": "wa"},
            {"id": "slack", "next": "record"},
            {"id": "wa", "next": "record"},
            {"id": "record"},
        )
    )
    assert guards["record"] == {"any": [_passed("check", True), _passed("check", False)]}


def test_an_arm_that_skips_ahead_still_ors_correctly() -> None:
    """`else` jumping straight to the rejoin is the common "only do the extra
    step when it matters" shape — both ways of arriving must be kept."""
    guards = lower_pointers(
        _steps(
            {"id": "check", "then": "slack", "else": "record"},
            {"id": "slack", "next": "record"},
            {"id": "record"},
        )
    )
    assert guards["record"] == {"any": [_passed("check", False), _passed("check", True)]}


def test_nested_branch_propagates_parent_guard() -> None:
    guards = lower_pointers(
        _steps(
            {"id": "a", "then": "b", "else": "skip"},
            {"id": "b", "then": "c", "else": "skip"},
            {"id": "c"},
            {"id": "skip"},
        )
    )
    assert guards["c"] == {"all": [_passed("a", True), _passed("b", True)]}


def test_explicit_when_is_conjoined() -> None:
    manual = {"ref": "steps.x.output.passed", "equals": True}
    guards = lower_pointers(
        _steps(
            {"id": "x", "next": "cond"},
            {"id": "cond", "then": "y", "else": "z"},
            {"id": "y", "when": manual},
            {"id": "z"},
        )
    )
    assert guards["y"] == {"all": [manual, _passed("cond", True)]}


def test_a_linear_document_needs_no_pointers_at_all() -> None:
    """Execution is array order + guards, so an unpointed step is unguarded, not
    unreachable. This is what keeps a plain sequence trivial to author."""
    guards = lower_pointers(_steps({"id": "a"}, {"id": "b"}, {"id": "c"}))
    assert guards == {"a": None, "b": None, "c": None}


@pytest.mark.parametrize(
    "steps,match",
    [
        (_steps({"id": "c", "next": "x", "then": "y", "else": "z"}), "both"),
        # one arm alone is legal — the other outcome simply runs nothing further
        (_steps({"id": "c", "then": "x"}, {"id": "x"}), None),
        (_steps({"id": "c", "else": "x"}, {"id": "x"}), None),
        (_steps({"id": "c", "next": "ghost"}), "unknown step"),
        (_steps({"id": "c", "next": "c"}), "itself"),
        # a cycle cannot become a linear guarded list
        (
            _steps({"id": "a", "next": "b"}, {"id": "b", "next": "c"}, {"id": "c", "next": "b"}),
            "cycle",
        ),
        (_steps({"id": "a", "next": "b"}, {"id": "b", "next": "a"}), "cycle"),
        (_steps({"id": "a"}, {"id": "a"}), "duplicate step id"),
        (_steps({"id": "a", "next": "b"}, {"id": "b"}), None),  # control: valid
    ],
)
def test_pointer_misuse_fails_loud(steps: list[dict[str, Any]], match: str | None) -> None:
    if match is None:
        lower_pointers(steps)
        return
    with pytest.raises(RouteError, match=match):
        lower_pointers(steps)


def test_unset_pointers_present_as_null_are_not_a_shape_error() -> None:
    """A serialized pydantic model carries `next`/`then`/`else` as null for the arms
    it doesn't use. Testing key PRESENCE called every such document a
    both-next-and-branch error, which is every document that round-trips."""
    steps = [
        {"id": "a", "next": "b", "then": None, "else": None},
        {"id": "b", "next": None, "then": None, "else": None},
    ]

    assert lower_pointers(steps) == {"a": None, "b": None}


def test_a_lone_then_guards_only_its_own_arm() -> None:
    """ "Only do X if Y" — the most common conditional there is. Requiring both arms
    could not express it at all: there is no step for the false outcome to run."""
    guards = lower_pointers(_steps({"id": "c", "then": "x"}, {"id": "x"}))

    assert guards == {"c": None, "x": {"ref": "steps.c.output.passed", "equals": True}}


def test_a_lone_else_guards_only_its_own_arm() -> None:
    guards = lower_pointers(_steps({"id": "c", "else": "x"}, {"id": "x"}))

    assert guards == {"c": None, "x": {"ref": "steps.c.output.passed", "equals": False}}
