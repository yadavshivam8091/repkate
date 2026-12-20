"""PhraseScheduleExtractor: NL scheduling phrases → ScheduleSpec (cron + tz).

Conservative — only emits a schedule when an explicit frequency is present, so a
bare time or unrelated text never auto-schedules.
"""

from __future__ import annotations

import pytest

from repkate_backend.modules.workflow_service.definition.schemas import WorkflowScheduler
from repkate_backend.modules.workflow_service.triggering import PhraseScheduleExtractor

extractor = PhraseScheduleExtractor()


@pytest.mark.parametrize(
    ("text", "cron"),
    [
        ("run this daily", "0 0 * * *"),
        ("download GST every day at 9am and send it", "0 9 * * *"),
        ("do it daily at 9:30am", "30 9 * * *"),
        ("send report every day at 6pm", "0 18 * * *"),
        ("run hourly", "0 * * * *"),
        ("every hour", "0 * * * *"),
        ("every 15 minutes", "*/15 * * * *"),
        ("poll every 2 hours", "0 */2 * * *"),
        ("run weekly", "0 0 * * 0"),
        ("every week at 8am", "0 8 * * 0"),
        ("run this every monday", "0 0 * * 1"),
        ("send it every friday at 5pm", "0 17 * * 5"),
        ("on tuesdays at 09:00", "0 9 * * 2"),
        ("run on weekdays at 9am", "0 9 * * 1-5"),
        ("monthly report", "0 0 1 * *"),
        ("every month at 7am", "0 7 1 * *"),
        ("at midnight every day", "0 0 * * *"),
        ("at 12pm daily", "0 12 * * *"),
    ],
)
def test_extracts_expected_cron(text: str, cron: str) -> None:
    spec = extractor.extract(text)
    assert isinstance(spec, WorkflowScheduler), text
    assert spec.cron_expression == cron
    assert spec.timezone == "UTC"


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "download my GST report and send on WhatsApp",  # no schedule language
        "the meeting is at 9am",  # bare time, no frequency → not a schedule
        "run it every 2 weeks",  # cron can't express; not matched
        "do this once",
    ],
)
def test_returns_none_without_explicit_frequency(text: str | None) -> None:
    assert extractor.extract(text) is None


def test_default_timezone_is_overridable() -> None:
    spec = extractor.extract("run daily", default_timezone="Asia/Kolkata")
    assert spec is not None
    assert spec.timezone == "Asia/Kolkata"


@pytest.mark.parametrize(
    ("text", "timezone"),
    [
        ("run weekdays at 10 AM Eastern Time", "America/New_York"),
        ("run daily at 8 AM Pacific Time", "America/Los_Angeles"),
        ("run every Monday at 9 AM Europe/London", "Europe/London"),
    ],
)
def test_explicit_timezone_overrides_default(text: str, timezone: str) -> None:
    spec = extractor.extract(text, default_timezone="UTC")
    assert spec is not None
    assert spec.timezone == timezone


def test_invalid_time_is_ignored_but_frequency_still_applies() -> None:
    # "at 99:99" is not a valid time → falls back to default time, daily still wins.
    spec = extractor.extract("run daily at 99:99")
    assert spec is not None
    assert spec.cron_expression == "0 0 * * *"
