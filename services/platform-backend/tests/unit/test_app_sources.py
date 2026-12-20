"""SOURCE resolvers (INTERFACE_SPEC_V2 §4.2): pure over projected rows, so
aggregates, series and groups come out final and the browser computes nothing."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import TypeAdapter

from repkate_backend.modules.workflow_app_service.exceptions import UnrecognisedCursorError
from repkate_backend.modules.workflow_app_service.schemas import AppRecordOut
from repkate_backend.modules.workflow_app_service.sources.aggregate import aggregate
from repkate_backend.modules.workflow_app_service.sources.groups import groups
from repkate_backend.modules.workflow_app_service.sources.history import history
from repkate_backend.modules.workflow_app_service.sources.latest import latest
from repkate_backend.modules.workflow_app_service.sources.predicates import Clock, compile_where
from repkate_backend.modules.workflow_app_service.sources.records import records
from repkate_backend.modules.workflow_app_service.sources.resolve import (
    Page,
    SectionData,
    resolve,
)
from repkate_backend.modules.workflow_app_service.sources.series import series
from repkate_backend.modules.workflow_app_service.spec.contracts import Transformer
from repkate_backend.modules.workflow_app_service.spec.grammar.predicates import Predicate
from repkate_backend.modules.workflow_app_service.spec.grammar.sources import (
    Aggregate,
    Groups,
    Series,
    Sort,
    Source,
)

KINDS = {"amount": "currency", "owner": "person", "created": "timestamp", "due": "timestamp"}
NOW = datetime(2026, 9, 10, 12, 0, tzinfo=UTC)
CLOCK = Clock(NOW, UTC)
_PREDS = TypeAdapter(list[Predicate])
_SOURCE = TypeAdapter(Source)


def kind_of(name: str) -> str | None:
    return KINDS.get(name) or {"subject": "subject", "state": "state", "updated": "updated"}.get(name)


def rec(subject: str, *, stage: str | None = None, state: str = "ok", updated: datetime | None = None, **fields: Any) -> AppRecordOut:
    return AppRecordOut(ref=subject.lower(), subject=subject, stage=stage, stage_label=stage, state=state, updated_at=updated, fields=fields)


def where(*preds: dict, state: dict | None = None, clock: Clock = CLOCK):
    return compile_where(_PREDS.validate_python(list(preds)), state=state or {}, kind_of=kind_of, clock=clock)


ROWS = [
    rec("Asha", stage="New", amount="₹1,20,000", owner="Priya", created="2026-08-30T10:00:00Z", due="2026-09-12"),
    rec("Ravi", stage="Won", amount=5000, owner="priya", created="2026-09-02T10:00:00Z", due="2026-09-01"),
    rec("Meera", stage="New", state="attention", amount=None, owner="Karan", created="2026-09-09T10:00:00Z"),
]


# ── predicates ──────────────────────────────────────────────────────────────


def test_eq_and_in_are_case_insensitive_for_text() -> None:
    test, errors = where({"kind": "eq", "field": "owner", "value": "PRIYA"})
    assert [r.subject for r in ROWS if test(r)] == ["Asha", "Ravi"] and errors == []
    test, _ = where({"kind": "in", "field": "stage", "values": ["won"]})
    assert [r.subject for r in ROWS if test(r)] == ["Ravi"]


def test_currency_compares_as_a_number_whatever_the_formatting() -> None:
    test, _ = where({"kind": "gt", "field": "amount", "value": 10000})
    assert [r.subject for r in ROWS if test(r)] == ["Asha"]
    test, _ = where({"kind": "empty", "field": "amount"})
    assert [r.subject for r in ROWS if test(r)] == ["Meera"]


def test_state_values_bind_from_the_request_and_unset_paths_are_no_ops() -> None:
    pred = {"kind": "eq", "field": "owner", "value": {"$state": "/filters/owner"}}
    test, errors = where(pred, state={"/filters/owner": "Karan"})
    assert [r.subject for r in ROWS if test(r)] == ["Meera"] and errors == []
    test, errors = where(pred, state={})
    assert all(test(r) for r in ROWS), "nothing hidden by accident"
    assert errors == ["/filters/owner isn't set"]
    test, errors = where(pred, state={"/filters/owner": ""})
    assert all(test(r) for r in ROWS) and errors == [], "a cleared filter matches everything"


def test_today_and_durations_resolve_against_the_clock() -> None:
    test, _ = where({"kind": "lt", "field": "due", "value": "today"})
    assert [r.subject for r in ROWS if test(r)] == ["Ravi"], "overdue"
    test, _ = where({"kind": "older_than", "field": "created", "than": "3d"})
    assert [r.subject for r in ROWS if test(r)] == ["Asha", "Ravi"]
    test, _ = where({"kind": "newer_than", "field": "created", "than": "2d"})
    assert [r.subject for r in ROWS if test(r)] == ["Meera"]


def test_within_reads_the_calendar_in_the_callers_timezone() -> None:
    kolkata = ZoneInfo("Asia/Kolkata")
    # 01:00 IST on 1 Sep is still 31 Aug in UTC; the row landed at 22:30 IST on 31 Aug.
    clock = Clock(datetime(2026, 9, 1, 1, 0, tzinfo=kolkata), kolkata)
    row = rec("Late", created="2026-08-31T17:00:00Z")
    test, _ = where({"kind": "within", "field": "created", "period": "today"}, clock=clock)
    assert not test(row), "yesterday in Kolkata"
    test, _ = where({"kind": "within", "field": "created", "period": "today"}, clock=Clock(clock.now, UTC))
    assert test(row), "still today in UTC"
    test, errors = where({"kind": "within", "field": "created", "period": {"$state": "/range"}}, state={"/range": "this_week"}, clock=clock)
    assert test(row) and errors == []


# ── resolvers ───────────────────────────────────────────────────────────────


def test_records_filter_sort_and_page_server_side() -> None:
    test, _ = where({"kind": "eq", "field": "stage", "value": "New"})
    page, cursor = records(ROWS, where=test, sort=Sort(field="amount", dir="desc"), kind_of=kind_of, cursor=None, limit=1)
    assert [r.subject for r in page] == ["Asha"] and cursor == "1"
    page, cursor = records(ROWS, where=test, sort=Sort(field="amount", dir="desc"), kind_of=kind_of, cursor=cursor, limit=1)
    assert [r.subject for r in page] == ["Meera"] and cursor is None, "no value sorts last"
    with pytest.raises(UnrecognisedCursorError):
        records(ROWS, where=test, sort=None, kind_of=kind_of, cursor="abc", limit=1)


def test_aggregate_counts_or_sums() -> None:
    test, _ = where()
    assert aggregate(ROWS, Aggregate(kind="aggregate"), where=test) == 3
    assert aggregate(ROWS, Aggregate(kind="aggregate", fn="sum", field="amount"), where=test) == 125000


def test_series_buckets_by_day_across_a_month_boundary_with_gaps_filled() -> None:
    test, _ = where()
    points = series(ROWS[:2], Series(kind="series", by="created", period="day"), where=test, clock=CLOCK)
    assert [(p.bucket, p.value) for p in points] == [
        ("2026-08-30", 1), ("2026-08-31", 0), ("2026-09-01", 0), ("2026-09-02", 1),
    ]
    points = series(ROWS, Series(kind="series", by="created", period="week"), where=test, clock=CLOCK)
    assert [(p.bucket, p.value) for p in points] == [("2026-08-24", 1), ("2026-08-31", 1), ("2026-09-07", 1)]
    points = series(ROWS, Series(kind="series", by="created", period="month", split_by="owner"), where=test, clock=CLOCK)
    assert [(p.bucket, p.split, p.value) for p in points] == [
        ("2026-08", "Karan", 0), ("2026-08", "Priya", 1), ("2026-08", "priya", 0),
        ("2026-09", "Karan", 1), ("2026-09", "Priya", 0), ("2026-09", "priya", 1),
    ]


def test_groups_order_biggest_first_except_stages_which_keep_their_declared_order() -> None:
    test, _ = where()
    by_owner = groups(ROWS + [rec("X", owner=None)], Groups(kind="groups", by="owner"), where=test, stages=[])
    assert [(g.key, g.label, g.value) for g in by_owner] == [
        ("Karan", "Karan", 1), ("Priya", "Priya", 1), ("priya", "priya", 1), ("", "Not set", 1),
    ]
    by_stage = groups(ROWS, Groups(kind="groups", by="stage"), where=test, stages=["New", "Contacted", "Won"])
    assert [(g.key, g.value) for g in by_stage] == [("New", 2), ("Contacted", 0), ("Won", 1)]


def test_latest_is_the_newest_row_that_holds_the_field() -> None:
    rows = [
        rec("Mon", updated=datetime(2026, 9, 1, tzinfo=UTC), summary="old"),
        rec("Mon", updated=datetime(2026, 9, 8, tzinfo=UTC), summary=""),
        rec("Mon", updated=datetime(2026, 9, 7, tzinfo=UTC), summary="7 leads, 2 won"),
    ]
    assert latest(rows, "summary") == "7 leads, 2 won"


LENS = Transformer.model_validate({
    "out": {
        "subject": "{{$.inputs.lead}}",
        "stages": [
            {"step": "remind", "stage": "reminded", "label": "Reminded"},
            {"step": "close", "stage": "won", "label": "Won"},
        ],
    }
})


def _run(run_id: str, lead: str, at: datetime, steps: dict[str, str]) -> Any:
    return SimpleNamespace(
        run_id=run_id, status="completed", inputs={"lead": lead}, outputs={},
        step_status={s: {"status": st, "at": at.isoformat()} for s, st in steps.items()},
        started_at=at, finished_at=at,
    )


def test_history_is_every_run_on_the_same_subject_oldest_first() -> None:
    runs = [
        _run("r3", "asha", datetime(2026, 9, 5, tzinfo=UTC), {"remind": "completed", "close": "completed"}),
        _run("r2", "Ravi", datetime(2026, 9, 3, tzinfo=UTC), {"remind": "completed"}),
        _run("r1", "Asha", datetime(2026, 9, 1, tzinfo=UTC), {"remind": "completed"}),
        _run("r0", "Asha", datetime(2026, 8, 20, tzinfo=UTC), {"remind": "failed"}),
    ]
    events = history(runs, LENS, subject="Asha", part="Follow-up")
    assert [(e.at.day if e.at else None, e.label, e.state) for e in events] == [
        (20, "Reminded", "attention"), (1, "Reminded", "ok"), (5, "Reminded", "ok"), (5, "Won", "ok"),
    ]
    plain = Transformer.model_validate({"out": {"subject": "{{$.inputs.lead}}"}})
    events = history(runs[2:], plain, subject="Asha", part="Follow-up")
    assert [(e.label, e.part) for e in events] == [("Follow-up", "Follow-up"), ("Follow-up", "Follow-up")]


async def test_resolve_reports_a_store_that_did_not_answer_per_source_and_never_raises() -> None:
    sources = {
        "rows": _SOURCE.validate_python({"kind": "records"}),
        "open": _SOURCE.validate_python({"kind": "aggregate"}),
        "trend": _SOURCE.validate_python({"kind": "series", "by": "created"}),
        "elsewhere": _SOURCE.validate_python({"kind": "aggregate", "section": "Other"}),
    }

    async def load(name: str | None) -> SectionData | None:
        return SectionData(name="Leads", facts=None, error="Google Sheets didn't answer") if name is None else None

    out = await resolve(sources, load=load, state={}, clock=CLOCK, page=Page())
    assert out["rows"].rows == [] and out["rows"].error == "Google Sheets didn't answer"
    assert out["open"].value is None and out["open"].error == "Google Sheets didn't answer"
    assert out["trend"].series is None and out["trend"].error == "Google Sheets didn't answer"
    assert out["elsewhere"].error == "No part named 'Other'"
