"""Evaluate grammar predicates against a row. `$state` values come from the
request; `today` and calendar periods resolve in the caller's timezone."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

from ..schemas import AppRecordOut
from ..spec.grammar.expressions import TODAY, StateRef
from ..spec.grammar.sources import NUMERIC_KINDS, TIMESTAMP_KINDS

Test = Callable[[AppRecordOut], bool]
KindOf = Callable[[str], str | None]

_DURATION = re.compile(r"^(\d+)([hdw])$")
_UNIT = {"h": timedelta(hours=1), "d": timedelta(days=1), "w": timedelta(weeks=1)}
_NUMBER_NOISE = re.compile(r"[,\s₹$€£%]")


@dataclass(frozen=True)
class Clock:
    """`now` and the timezone `today`/`within` are read in."""

    now: datetime
    tz: tzinfo

    @classmethod
    def at(cls, tz: tzinfo = UTC) -> Clock:
        return cls(datetime.now(tz), tz)

    def start_of_today(self) -> datetime:
        local = self.now.astimezone(self.tz)
        return local.replace(hour=0, minute=0, second=0, microsecond=0)

    def period(self, name: str) -> tuple[datetime, datetime] | None:
        """[start, end) of the current calendar period, or None for an unknown name."""
        day = self.start_of_today()
        if name == "today":
            return day, day + timedelta(days=1)
        if name == "this_week":
            start = day - timedelta(days=day.weekday())
            return start, start + timedelta(weeks=1)
        if name == "this_month":
            start = day.replace(day=1)
            return start, _add_months(start, 1)
        if name == "this_quarter":
            start = day.replace(month=day.month - (day.month - 1) % 3, day=1)
            return start, _add_months(start, 3)
        return None


def _add_months(at: datetime, months: int) -> datetime:
    month = at.month - 1 + months
    return at.replace(year=at.year + month // 12, month=month % 12 + 1)


def value_of(record: AppRecordOut, field: str) -> Any:
    """A native (`subject`, `stage`, `state`, `updated`) or a row field."""
    if field == "subject":
        return record.subject
    if field == "stage":
        return record.stage_label or record.stage
    if field == "state":
        return record.state
    if field in ("updated", "updated_at"):
        return record.updated_at
    return record.fields.get(field)


def as_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(_NUMBER_NOISE.sub("", str(value)))
    except ValueError:
        return None


def as_datetime(value: Any) -> datetime | None:
    """Aware datetime; naive values are read as UTC. None when it isn't one."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return as_datetime(datetime.fromisoformat(text))
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def is_empty(value: Any) -> bool:
    return value is None or (isinstance(value, str | list | dict) and not str(value).strip())


def duration(text: str) -> timedelta | None:
    match = _DURATION.match(text)
    return int(match.group(1)) * _UNIT[match.group(2)] if match else None


def compile_where(
    predicates: list[Any], *, state: dict[str, Any], kind_of: KindOf, clock: Clock
) -> tuple[Test, list[str]]:
    """One test for the whole `where[]`, plus plain-words problems. A predicate
    whose `$state` path is missing becomes a no-op so nothing is hidden by accident."""
    tests: list[Test] = []
    errors: list[str] = []
    for predicate in predicates:
        test = _compile(predicate, state, kind_of, clock, errors)
        if test is not None:
            tests.append(test)
    return (lambda record: all(test(record) for test in tests)), errors


_UNBOUND = object()


def _bind(value: Any, state: dict[str, Any], errors: list[str]) -> Any:
    """A literal as is; a `$state` ref from the request (unset → no-op)."""
    if not isinstance(value, StateRef):
        return value
    if value.state not in state:
        errors.append(f"{value.state} isn't set")
        return _UNBOUND
    bound = state[value.state]
    return _UNBOUND if is_empty(bound) else bound


def _compile(
    predicate: Any, state: dict[str, Any], kind_of: KindOf, clock: Clock, errors: list[str]
) -> Test | None:
    field, kind = predicate.field, kind_of(predicate.field)
    fkind = predicate.kind

    if fkind == "empty":
        return lambda r: is_empty(value_of(r, field))
    if fkind == "not_empty":
        return lambda r: not is_empty(value_of(r, field))
    if fkind in ("older_than", "newer_than"):
        delta = duration(predicate.than)
        if delta is None:
            errors.append(f"{predicate.than!r} isn't a period like 3d or 24h")
            return None
        edge = clock.now - delta
        older = fkind == "older_than"
        return lambda r: (
            (ts := as_datetime(value_of(r, field))) is not None and ((ts < edge) if older else (ts >= edge))
        )
    if fkind == "within":
        name = _bind(predicate.period, state, errors)
        if name is _UNBOUND:
            return None
        bounds = clock.period(str(name))
        if bounds is None:
            errors.append(f"{name!r} isn't a period the app knows")
            return None
        start, end = bounds
        return lambda r: (ts := as_datetime(value_of(r, field))) is not None and start <= ts < end
    if fkind == "in":
        values = _bind(predicate.values, state, errors)
        if values is _UNBOUND:
            return None
        wanted = {_norm(kind, v, clock) for v in (values if isinstance(values, list) else [values])}
        return lambda r: _norm(kind, value_of(r, field), clock) in wanted

    value = _bind(predicate.value, state, errors)
    if value is _UNBOUND:
        return None
    if fkind == "eq":
        return lambda r: _norm(kind, value_of(r, field), clock) == _norm(kind, value, clock)
    if fkind in ("gt", "lt"):
        greater = fkind == "gt"
        return lambda r: (
            (order := _compare(kind, value_of(r, field), value, clock)) is not None
            and (order > 0 if greater else order < 0)
        )
    errors.append(f"{fkind!r} isn't a filter the app knows")
    return None


def _norm(kind: str | None, value: Any, clock: Clock) -> Any:
    """The comparable form: numbers for money/quantity, dates for timestamps
    (`today` is the current date), otherwise case-folded text."""
    if kind in NUMERIC_KINDS:
        return as_number(value)
    if kind in TIMESTAMP_KINDS:
        if value == TODAY:
            return clock.start_of_today().date()
        ts = as_datetime(value)
        return ts.astimezone(clock.tz).date() if ts else None
    if value is None:
        return None
    return str(value).strip().casefold()


def _compare(kind: str | None, left: Any, right: Any, clock: Clock) -> int | None:
    """-1 / 0 / 1, or None when the two can't be compared."""
    if kind in NUMERIC_KINDS or (kind is None and as_number(left) is not None and as_number(right) is not None):
        a, b = as_number(left), as_number(right)
    elif kind in TIMESTAMP_KINDS or right == TODAY or isinstance(left, datetime | date):
        a = as_datetime(left)
        b = clock.start_of_today() if right == TODAY else as_datetime(right)
    else:
        a, b = _norm(None, left, clock), _norm(None, right, clock)
    if a is None or b is None:
        return None
    return (a > b) - (a < b)
