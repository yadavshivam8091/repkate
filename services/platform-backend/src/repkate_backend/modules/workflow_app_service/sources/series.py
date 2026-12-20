"""`series`: counts per day / week / month along a timestamp field, gaps filled
with zeroes so a line can be drawn, optionally split by a groupable field."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..schemas import AppRecordOut, SeriesPointOut
from ..spec.grammar.sources import Series
from .predicates import Clock, Test, as_datetime, value_of

#: ponytail: a series longer than this is clipped to its newest buckets; a
#: Trend block has nowhere to draw more anyway.
MAX_BUCKETS = 400


def series(
    rows: list[AppRecordOut], source: Series, *, where: Test, clock: Clock
) -> list[SeriesPointOut]:
    counts: dict[tuple[date, str | None], int] = {}
    for row in rows:
        if not where(row):
            continue
        ts = as_datetime(value_of(row, source.by))
        if ts is None:
            continue
        bucket = _bucket(ts.astimezone(clock.tz).date(), source.period)
        split = _split(value_of(row, source.split_by)) if source.split_by else None
        counts[(bucket, split)] = counts.get((bucket, split), 0) + 1
    if not counts:
        return []
    buckets = _fill(min(b for b, _ in counts), max(b for b, _ in counts), source.period)
    splits = sorted({s for _, s in counts}, key=lambda s: (s is None, s or ""))
    return [
        SeriesPointOut(bucket=_label(bucket, source.period), value=counts.get((bucket, split), 0), split=split)
        for bucket in buckets
        for split in splits
    ]


def _bucket(day: date, period: str) -> date:
    if period == "week":
        return day - timedelta(days=day.weekday())
    if period == "month":
        return day.replace(day=1)
    return day


def _next(day: date, period: str) -> date:
    if period == "week":
        return day + timedelta(weeks=1)
    if period == "month":
        return (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return day + timedelta(days=1)


def _fill(first: date, last: date, period: str) -> list[date]:
    out = [first]
    while out[-1] < last:
        out.append(_next(out[-1], period))
    return out[-MAX_BUCKETS:]


def _label(day: date, period: str) -> str:
    return day.strftime("%Y-%m") if period == "month" else day.isoformat()


def _split(value: Any) -> str:
    return "" if value in (None, "") else str(value)
