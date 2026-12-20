"""`latest`: the newest value a part produced for a field."""

from __future__ import annotations

from ..schemas import AppRecordOut
from .predicates import is_empty, value_of


def latest(rows: list[AppRecordOut], field: str) -> str | None:
    """Rows arrive newest first; the first row holding the field wins."""
    ordered = sorted(rows, key=lambda r: (r.updated_at is None, r.updated_at or 0), reverse=True)
    return next((str(value_of(r, field)) for r in ordered if not is_empty(value_of(r, field))), None)
