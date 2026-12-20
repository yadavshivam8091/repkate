"""`aggregate`: count of matching rows, or sum of a numeric field."""

from __future__ import annotations

from ..schemas import AppRecordOut
from ..spec.grammar.sources import Aggregate
from .predicates import Test, as_number, value_of


def aggregate(rows: list[AppRecordOut], source: Aggregate, *, where: Test) -> int | float:
    kept = [row for row in rows if where(row)]
    if source.fn == "count" or not source.field:
        return len(kept)
    total = sum(as_number(value_of(row, source.field)) or 0.0 for row in kept)
    return int(total) if total.is_integer() else round(total, 2)
