"""Natural-language → schedule extractor — "make the scheduler JSON from words". One swappable object that turns scheduling phrases in the user's prompt ("run this"""

from __future__ import annotations

import re
from typing import Protocol, runtime_checkable

from repkate_backend.modules.workflow_service.definition.schemas import WorkflowScheduler


@runtime_checkable
class ScheduleExtractorPort(Protocol):
    """Parse a prompt into a schedule, or ``None`` if it asks for no schedule."""

    def extract(
        self, text: str | None, *, default_timezone: str = "UTC"
    ) -> WorkflowScheduler | None: ...


#: cron day-of-week numbering: 0 = Sunday … 6 = Saturday.
_WEEKDAYS: dict[str, int] = {
    "sunday": 0,
    "monday": 1,
    "tuesday": 2,
    "wednesday": 3,
    "thursday": 4,
    "friday": 5,
    "saturday": 6,
}

_TIME_RE = re.compile(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b")
_EVERY_MINUTES_RE = re.compile(r"\bevery\s+(\d+)\s*(?:minutes|minute|mins|min)\b")
_EVERY_HOURS_RE = re.compile(r"\bevery\s+(\d+)\s*(?:hours|hour|hrs|hr)\b")
_RECUR_WORD_RE = re.compile(r"\b(every|each|on)\b")
_IANA_TIMEZONE_RE = re.compile(r"\b([A-Za-z]+/[A-Za-z_+-]+(?:/[A-Za-z_+-]+)?)\b")
_TIMEZONE_ALIASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:eastern time|et|est|edt)\b"), "America/New_York"),
    (re.compile(r"\b(?:central time|ct|cst|cdt)\b"), "America/Chicago"),
    (re.compile(r"\b(?:mountain time|mt|mst|mdt)\b"), "America/Denver"),
    (re.compile(r"\b(?:pacific time|pt|pst|pdt)\b"), "America/Los_Angeles"),
    (re.compile(r"\b(?:india standard time)\b"), "Asia/Kolkata"),
    (re.compile(r"\b(?:greenwich mean time|gmt|utc)\b"), "UTC"),
)


class PhraseScheduleExtractor:
    """Deterministic phrase/regex extractor for the common recurrence patterns."""

    def extract(
        self, text: str | None, *, default_timezone: str = "UTC"
    ) -> WorkflowScheduler | None:
        if not text:
            return None
        t = text.lower()
        hour, minute = self._parse_time(t)
        cron = self._cron(t, hour, minute)
        if cron is None:
            return None
        timezone = self._parse_timezone(text) or default_timezone
        return WorkflowScheduler(cron_expression=cron, timezone=timezone)

    # -- internals -----------------------------------------------------------

    def _parse_timezone(self, text: str) -> str | None:
        iana = _IANA_TIMEZONE_RE.search(text)
        if iana:
            return iana.group(1)
        lowered = text.lower()
        for pattern, timezone in _TIMEZONE_ALIASES:
            if pattern.search(lowered):
                return timezone
        return None

    def _parse_time(self, t: str) -> tuple[int | None, int | None]:
        m = _TIME_RE.search(t)
        if not m:
            return None, None
        hour = int(m.group(1))
        minute = int(m.group(2)) if m.group(2) else 0
        meridiem = m.group(3)
        if meridiem == "pm" and hour < 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        if hour > 23 or minute > 59:
            return None, None
        return hour, minute

    def _cron(self, t: str, hour: int | None, minute: int | None) -> str | None:
        h = hour if hour is not None else 0
        m = minute if minute is not None else 0

        # exact intervals (cron expresses these precisely)
        every_min = _EVERY_MINUTES_RE.search(t)
        if every_min:
            n = int(every_min.group(1))
            return f"*/{n} * * * *" if 1 <= n <= 59 else None
        every_hr = _EVERY_HOURS_RE.search(t)
        if every_hr:
            n = int(every_hr.group(1))
            return f"{m} */{n} * * *" if 1 <= n <= 23 else None
        if re.search(r"\bevery minute\b", t):
            return "* * * * *"
        if re.search(r"\b(hourly|every hour|each hour)\b", t):
            return f"{m} * * * *"

        # specific weekday ("every monday", "on tuesdays", "each friday at 9am")
        if _RECUR_WORD_RE.search(t):
            for name, dow in _WEEKDAYS.items():
                if re.search(rf"\b{name}s?\b", t):
                    return f"{m} {h} * * {dow}"

        if re.search(r"\b(weekday|weekdays|business day|business days)\b", t):
            return f"{m} {h} * * 1-5"
        if re.search(r"\b(weekly|every week|each week)\b", t):
            return f"{m} {h} * * 0"
        if re.search(r"\b(monthly|every month|each month)\b", t):
            return f"{m} {h} 1 * *"
        if re.search(r"\b(daily|every day|each day|everyday)\b", t):
            return f"{m} {h} * * *"

        # no explicit frequency → do NOT auto-schedule (a bare "at 9am" is not enough).
        return None
