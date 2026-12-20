"""`groups`: count per value of a groupable field. Stages keep the order the
section declares (zeroes included); everything else is biggest first."""

from __future__ import annotations

from ..schemas import AppRecordOut, GroupOut
from ..spec.grammar.sources import Groups
from .predicates import Test, is_empty, value_of

_STATE_LABELS = {"ok": "Fine", "attention": "Needs attention", "pending": "In progress"}
NOT_SET = "Not set"


def groups(
    rows: list[AppRecordOut], source: Groups, *, where: Test, stages: list[str]
) -> list[GroupOut]:
    counts: dict[str, int] = {}
    for row in rows:
        if not where(row):
            continue
        raw = value_of(row, source.by)
        key = "" if is_empty(raw) else str(raw)
        counts[key] = counts.get(key, 0) + 1
    if source.by == "stage" and stages:
        order = list(stages) + sorted(k for k in counts if k not in stages)
    else:
        order = sorted(counts, key=lambda k: (-counts[k], k == "", k.casefold()))
    return [GroupOut(key=key, label=_label(source.by, key), value=counts.get(key, 0)) for key in order]


def _label(field: str, key: str) -> str:
    if not key:
        return NOT_SET
    return _STATE_LABELS.get(key, key) if field == "state" else key
