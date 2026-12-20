"""The four figures Overview leads with, and the fortnight behind them.

These are DERIVED, not authored — so the rules about what they count are the
only thing keeping them honest. Each test pins one of those rules.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from repkate_backend.modules.workflow_app_service.schemas import SectionViewOut
from repkate_backend.modules.workflow_app_service.service import (
    _app_tiles,
    _trend_series,
)


def _section(
    name: str = "Check a GST number",
    *,
    live: bool = True,
    rows: int = 0,
    attention: int = 0,
) -> SectionViewOut:
    return SectionViewOut(
        id=f"pasec_{name}",
        name=name,
        icon=None,
        position=0,
        design_status="ready" if live else "unpublished",
        is_live=live,
        total_rows=rows,
        attention_rows=attention,
    )


def _by_id(tiles: list) -> dict[str, object]:
    return {tile.id: tile for tile in tiles}


def test_records_counts_a_switched_off_section_too() -> None:
    """It still holds what it built. Hiding it makes the app look emptier than
    it is, and the person switching it back on has not lost anything."""
    tiles = _by_id(
        _app_tiles(
            [_section("A", live=True, rows=5), _section("B", live=False, rows=9)],
            _trend_series({}, days=14),
        )
    )

    assert tiles["held"].value == "14"


def test_needs_you_ignores_a_switched_off_section() -> None:
    """A section that is not running cannot be waiting on anybody."""
    tiles = _by_id(
        _app_tiles(
            [_section("A", live=True, attention=2), _section("B", live=False, attention=7)],
            _trend_series({}, days=14),
        )
    )

    assert tiles["needs_you"].value == "2"
    assert tiles["needs_you"].tone == "urgent"


def test_nothing_waiting_reads_as_good_not_as_zero() -> None:
    tiles = _by_id(_app_tiles([_section(live=True, rows=3)], _trend_series({}, days=14)))

    assert tiles["needs_you"].value == "0"
    assert tiles["needs_you"].tone == "positive"
    assert tiles["needs_you"].note == "All good"


def test_the_fourth_card_is_failures_when_there_are_any() -> None:
    today = datetime.now(UTC).date()
    trend = _trend_series({today: (4, 3)}, days=14)

    tiles = _by_id(_app_tiles([_section(live=True)], trend))

    assert tiles["failed"].value == "3"
    assert tiles["failed"].tone == "urgent"
    assert "not_set_up" not in tiles, "an app cannot show both fourth cards"


def test_the_fourth_card_falls_back_to_what_is_not_set_up() -> None:
    tiles = _by_id(
        _app_tiles(
            [_section("A", live=True), _section("Vendor ledger", live=False)],
            _trend_series({}, days=14),
        )
    )

    assert tiles["not_set_up"].value == "1"
    #: One dormant section is worth naming; three is a list, so it says nothing.
    assert tiles["not_set_up"].note == "Vendor ledger"


def test_a_healthy_app_gets_three_cards_not_a_fourth_reading_zero() -> None:
    tiles = _app_tiles([_section(live=True, rows=3)], _trend_series({}, days=14))

    assert [tile.id for tile in tiles] == ["held", "needs_you", "ran_today"]


def test_ran_today_compares_against_yesterday_and_stays_quiet_when_equal() -> None:
    today = datetime.now(UTC).date()
    yesterday = today - timedelta(days=1)

    rising = _by_id(
        _app_tiles([_section()], _trend_series({today: (7, 0), yesterday: (2, 0)}, days=14))
    )
    assert rising["ran_today"].note == "5 more than yesterday"

    falling = _by_id(
        _app_tiles([_section()], _trend_series({today: (2, 0), yesterday: (7, 0)}, days=14))
    )
    assert falling["ran_today"].note == "5 fewer than yesterday"

    same = _by_id(
        _app_tiles([_section()], _trend_series({today: (3, 0), yesterday: (3, 0)}, days=14))
    )
    # "The same as yesterday" is a sentence that earns no space.
    assert same["ran_today"].note is None


def test_every_tile_carries_the_number_behind_its_value() -> None:
    """The count-up animation needs the integer, not a parsed string."""
    tiles = _app_tiles([_section(live=True, rows=5, attention=2)], _trend_series({}, days=14))

    assert all(tile.count is not None for tile in tiles)
    assert all(str(tile.count) == tile.value for tile in tiles)


def test_the_trend_fills_the_days_nothing_happened() -> None:
    """A chart that hides its zeroes describes a different week on a quiet one."""
    today = datetime.now(UTC).date()

    trend = _trend_series({today: (4, 1)}, days=14)

    assert len(trend) == 14
    assert [point.day for point in trend] == sorted(point.day for point in trend)
    assert trend[-1].day == today
    assert (trend[-1].runs, trend[-1].failed) == (4, 1)
    assert all(point.runs == 0 for point in trend[:-1])


def test_a_day_outside_the_window_is_not_drawn() -> None:
    stale = date(2020, 1, 1)

    trend = _trend_series({stale: (99, 99)}, days=14)

    assert sum(point.runs for point in trend) == 0
