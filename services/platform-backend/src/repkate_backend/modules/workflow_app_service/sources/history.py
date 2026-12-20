"""`history`: every run that touched one record (same projected subject key),
as ordered events. Label = the stage label, or the part's name when the part
declares no stages; state = ok / attention / pending from the run."""

from __future__ import annotations

from typing import Any

from ..schemas import HistoryEventOut
from ..spec.contracts import Transformer
from ..spec.project import row_of, run_facts_of, state_of, timeline_of
from .predicates import as_datetime

_MILESTONE_STATE = {"done": "ok", "failed": "attention"}


def history(runs: list[Any], transformer: Transformer, *, subject: str, part: str) -> list[HistoryEventOut]:
    wanted = _norm(subject)
    events: list[HistoryEventOut] = []
    for run in runs:
        row = row_of(transformer, run)
        if row is None or _norm(row.subject_key) != wanted:
            continue
        milestones = [m for m in timeline_of(transformer, run) if m["state"] in _MILESTONE_STATE]
        if milestones:
            events += [
                HistoryEventOut(
                    at=as_datetime(m["at"]), label=m["label"], state=_MILESTONE_STATE[m["state"]], part=part
                )
                for m in milestones
            ]
        else:
            events.append(
                HistoryEventOut(
                    at=run.finished_at or run.started_at,
                    label=part,
                    state=state_of(run, run_facts_of(run)),
                    part=part,
                )
            )
    return sorted(events, key=lambda e: (e.at is None, e.at or 0))


def _norm(value: str) -> str:
    return value.strip().casefold()
