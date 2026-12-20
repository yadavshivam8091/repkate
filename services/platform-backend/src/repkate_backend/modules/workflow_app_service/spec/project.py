"""Run facts → business rows, at READ time.

The transform itself is `apply.build_row`, unchanged and still pure — this
module only feeds it: it turns a stored `product_app_run` into the `RunFacts`
shape that function already takes, and derives the two things that used to be
stored columns (state, and the expanded milestone timeline).

Why derived rather than stored: one run may be read by sections in several apps
through different lenses — HR reads a run as a candidate, the founder reads the
same run as a role — so a stored subject or stage would be right for one
section and wrong for every other. See RUN_PROJECTION.md.
"""

from __future__ import annotations

from typing import Any

from .apply import Row, RunFacts, build_row
from .contracts import Transformer

#: Run statuses that mean "still going" — the row is real, just unfinished.
_IN_FLIGHT = frozenset({"queued", "running", "waiting", "waiting_approval", "paused"})


def run_facts_of(run: Any) -> RunFacts:
    """A stored run row in the shape the pure transform takes.

    `step_status` is stored rich (`{step: {status, at}}`) so an expanded row can
    say WHEN each milestone happened; `build_row` only asks "did this step
    complete", so it is flattened here rather than complicating the transform.
    """
    return RunFacts(
        inputs=_dict(run.inputs),
        outputs=_dict(run.outputs),
        step_status={
            step: str(entry.get("status") or "")
            for step, entry in _dict(run.step_status).items()
            if isinstance(entry, dict)
        },
        occurrence_id=str(getattr(run, "run_id", "") or ""),
    )


def state_of(run: Any, facts: RunFacts) -> str:
    """`pending` while it runs · `attention` if anything failed · else `ok`.

    A failed STEP inside a run that finished still reads `attention`: the run
    ended, but something in it needs a person.
    """
    status = str(run.status or "")
    if any(step_status == "failed" for step_status in facts.step_status.values()):
        return "attention"
    if status == "failed":
        return "attention"
    if status in _IN_FLIGHT:
        return "pending"
    return "ok"


def row_of(transformer: Transformer, run: Any) -> Row | None:
    """One run as one business row, or None when its subject does not resolve."""
    facts = run_facts_of(run)
    row = build_row(transformer, facts)
    if row is None:
        return None
    # `build_row` derives state from step outcomes alone; a run's own status
    # knows more (in flight vs finished), and it wins.
    return Row(subject_key=row.subject_key, doc=row.doc, state=state_of(run, facts))


def timeline_of(transformer: Transformer, run: Any) -> list[dict[str, Any]]:
    """The expanded row: every milestone this section declares, in order, each
    marked done / failed / upcoming.

    Structure comes from the LENS (the stages a person agreed to), completion
    from the run. Steps are never named — a stage a run's era never had simply
    reads `upcoming`, which is also why an old run after a breaking republish
    shows a shortened, honest timeline rather than a wrong one.
    """
    stored = _dict(run.step_status)
    timeline: list[dict[str, Any]] = []
    for rule in transformer.out.stages:
        entry = stored.get(rule.step)
        status = str(entry.get("status") or "") if isinstance(entry, dict) else ""
        timeline.append(
            {
                "label": rule.label,
                "state": {"completed": "done", "failed": "failed"}.get(status, "upcoming"),
                "at": (entry.get("at") if isinstance(entry, dict) else None),
            }
        )
    return timeline


def stage_tiles(
    transformer: Transformer, counts_by_step: dict[str, int]
) -> list[dict[str, Any]]:
    """"12 at Interview" — the SQL GROUP BY, named through the lens.

    EVERY declared stage, in the order the lens declares them, including the
    ones nothing has reached yet: a pipeline that hides its empty stages
    describes a different pipeline on a quiet week, and "0 at Reconciled" is
    the useful half of that sentence. It also makes an app's own page and its
    marketplace listing agree — the listing already showed labels at zero,
    because a public app has no runs at all.

    Steps the lens does not name are still dropped: an unnamed step is not a
    milestone, and showing it under a machine name would be worse than omitting
    it.
    """
    return [
        {"label": rule.label, "count": counts_by_step.get(rule.step, 0)}
        for rule in transformer.out.stages
    ]


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
