"""step_id → when tree (JSON form) or None for unguarded steps.

Execution runs every step in array order and skips the ones whose guard is
false at run time — `next`/`then`/`else` pointers are lowered into that guard
here, once, rather than re-derived at every read.
"""

from __future__ import annotations

from typing import Any


class RouteError(Exception):
    """A workflow's next/then/else pointers don't form a valid, acyclic route."""


#: The field a `logic.condition.evaluate` step's output carries its result on —
#: what an implicit then/else guard compares against.
_VERDICT = "passed"


def lower_pointers(steps: list[dict[str, Any]]) -> dict[str, dict[str, Any] | None]:
    if not steps:
        return {}
    by_id: dict[str, dict[str, Any]] = {}
    for step in steps:
        step_id = step.get("id")
        if not isinstance(step_id, str) or not step_id:
            raise RouteError("every step needs a non-empty string id")
        if step_id in by_id:
            raise RouteError(f"duplicate step id {step_id!r}")
        by_id[step_id] = step

    incoming = _edges(by_id)
    order = _topological(by_id, incoming)

    guards: dict[str, dict[str, Any] | None] = {}
    for step_id in order:
        arrivals = incoming[step_id]
        if not arrivals:  # the entry step
            reached: dict[str, Any] | None = None
        else:
            ways = [_conjoin(guards[source], leaf) for source, leaf in arrivals]
            # Defensive: today every branch arm carries a leaf and unguarded spine
            # steps have a single `next`, so no arrival is None at a multi-parent
            # step. If one ever is, that way is unconditional and wins outright —
            # ANDing it into a disjunction would wrongly suppress the step.
            reached = None if any(way is None for way in ways) else _disjoin(ways)
        guards[step_id] = _conjoin(_explicit_when(by_id[step_id]), reached)
    return guards


def _edges(by_id: dict[str, dict[str, Any]]) -> dict[str, list[tuple[str, Any]]]:
    """target → [(source, branch leaf or None)], validating pointer shape."""
    incoming: dict[str, list[tuple[str, Any]]] = {step_id: [] for step_id in by_id}
    for step_id, step in by_id.items():
        # `is not None`, not `in`: a serialized model carries all three keys with
        # null for the unset ones, so a presence check calls every document a
        # both-next-and-branch error.
        has_next = step.get("next") is not None
        has_then = step.get("then") is not None
        has_else = step.get("else") is not None
        if has_next and (has_then or has_else):
            raise RouteError(
                f"step {step_id!r} has both `next` and `then`/`else` — a step either "
                "continues or branches, not both"
            )
        if has_next:
            targets = [(step["next"], None)]
        elif has_then or has_else:
            # Either arm may be absent, meaning that outcome runs nothing further —
            # the same thing an absent `next` means. Requiring both cannot express
            # "only do X if Y", which is the most common conditional there is.
            verdict = f"steps.{step_id}.output.{_VERDICT}"
            targets = [
                (step[arm], {"ref": verdict, "equals": arm == "then"})
                for arm in ("then", "else")
                if step.get(arm) is not None
            ]
        else:
            continue

        for target, leaf in targets:
            if not isinstance(target, str) or target not in by_id:
                raise RouteError(f"step {step_id!r} points at unknown step {target!r}")
            if target == step_id:
                raise RouteError(f"step {step_id!r} points at itself")
            incoming[target].append((step_id, leaf))
    return incoming


def _topological(
    by_id: dict[str, dict[str, Any]],
    incoming: dict[str, list[tuple[str, Any]]],
) -> list[str]:
    """Parents before children, so a step's guard is built from settled ones.

    Seeded from every step nothing points at — several roots are normal, since
    an unpointed step is unguarded rather than unreachable. Whatever cannot be
    ordered is in a cycle, which has no linear guarded form.
    """
    remaining = {step_id: len(arrivals) for step_id, arrivals in incoming.items()}
    queue = [step_id for step_id in by_id if not remaining[step_id]]
    ordered: list[str] = []
    while queue:
        step_id = queue.pop(0)
        ordered.append(step_id)
        step = by_id[step_id]
        for key in ("next", "then", "else"):
            target = step.get(key)
            if not isinstance(target, str):
                continue
            remaining[target] -= 1
            if remaining[target] == 0:
                queue.append(target)
    if len(ordered) != len(by_id):
        stuck = sorted(set(by_id) - set(ordered))
        raise RouteError(f"steps {stuck} form a pointer cycle; the flow must not loop")
    return ordered


def _explicit_when(step: dict[str, Any]) -> dict[str, Any] | None:
    when = step.get("when")
    return when if isinstance(when, dict) else None


def _conjoin(*parts: dict[str, Any] | None) -> dict[str, Any] | None:
    """Flatten non-None parts into one `all`. All-None yields None (unguarded)."""
    conjuncts: list[dict[str, Any]] = []
    for part in parts:
        if part is None:
            continue
        if set(part.keys()) == {"all"}:
            conjuncts.extend(part["all"])
        else:
            conjuncts.append(part)
    if not conjuncts:
        return None
    return conjuncts[0] if len(conjuncts) == 1 else {"all": conjuncts}


def _disjoin(parts: list[dict[str, Any]]) -> dict[str, Any]:
    """Flatten into one `any` — how a rejoin step's several arrivals combine."""
    disjuncts: list[dict[str, Any]] = []
    for part in parts:
        if set(part.keys()) == {"any"}:
            disjuncts.extend(part["any"])
        elif part not in disjuncts:  # both arms of one condition can coincide
            disjuncts.append(part)
    return disjuncts[0] if len(disjuncts) == 1 else {"any": disjuncts}
