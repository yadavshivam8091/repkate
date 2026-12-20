"""`records`: rows with where[] / sort / page applied server-side. Cursor is an
offset over the filtered list, like the store page's own cursor."""

from __future__ import annotations

from datetime import datetime

from ..exceptions import UnrecognisedCursorError
from ..schemas import AppRecordOut
from ..spec.grammar.sources import NUMERIC_KINDS, TIMESTAMP_KINDS, Sort
from .predicates import KindOf, Test, as_datetime, as_number, value_of


def records(
    rows: list[AppRecordOut],
    *,
    where: Test,
    sort: Sort | None,
    kind_of: KindOf,
    cursor: str | None,
    limit: int,
) -> tuple[list[AppRecordOut], str | None]:
    if cursor is not None and not cursor.isdigit():
        raise UnrecognisedCursorError("Unrecognised cursor")
    kept = [row for row in rows if where(row)]
    if sort is not None:
        kept = sorted_rows(kept, sort, kind_of)
    start = int(cursor or 0)
    page = kept[start : start + limit]
    return page, str(start + limit) if start + limit < len(kept) else None


def sorted_rows(rows: list[AppRecordOut], sort: Sort, kind_of: KindOf) -> list[AppRecordOut]:
    """Stable sort by one field; rows without a value go last either way."""
    kind = kind_of(sort.field)
    desc = sort.dir == "desc"

    def key(row: AppRecordOut) -> tuple[int, object]:
        raw = value_of(row, sort.field)
        if kind in NUMERIC_KINDS:
            value = as_number(raw)
        elif kind in TIMESTAMP_KINDS or isinstance(raw, datetime):
            value = as_datetime(raw)
        else:
            value = str(raw).casefold() if raw not in (None, "") else None
        return (1, 0) if value is None else (0, value)

    present = [r for r in rows if key(r)[0] == 0]
    missing = [r for r in rows if key(r)[0] == 1]
    return sorted(present, key=key, reverse=desc) + missing
