"""The transformer's three consumers stay separate on purpose.

The view embeds a first page (one round trip for a server render); pagination
continues ONE section's rows without touching tiles or other sections; expand
opens one row into its milestone timeline. One projection, three doors — and a
cursor survives the trip through all of them.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_app_service.constants import SECTION_ROW_LIMIT
from repkate_backend.modules.workflow_app_service.exceptions import SectionNotFoundError
from repkate_backend.modules.workflow_app_service.service import (
    WorkflowAppService,
    decode_cursor,
)

LENS = {
    "out": {
        "subject": "{{$.inputs.candidate_name}}",
        "stages": [
            {"step": "screen", "stage": "screening", "label": "Screening done"},
            {"step": "offer", "stage": "offer", "label": "Offer sent"},
        ],
        "fields": {},
    },
    "in": {"actions": {}},
}


def _run(index: int, *, name: str = "Ravi", steps: dict[str, str] | None = None) -> Any:
    at = datetime(2026, 8, 1, tzinfo=UTC) + timedelta(minutes=index)
    return SimpleNamespace(
        run_id=f"run_{index:04d}",
        status="completed",
        inputs={"candidate_name": name},
        outputs={},
        step_status={
            step: {"status": state, "at": at.isoformat()}
            for step, state in (steps or {"screen": "completed"}).items()
        },
        started_at=at,
        finished_at=None,
    )


class FakeRepo:
    def __init__(self, runs: list[Any]) -> None:
        self._runs = runs
        self.section_runs_calls: list[dict[str, Any]] = []
        self.stage_count_calls = 0

    async def get_app(self, app_id: str, account_id: str) -> Any:
        return SimpleNamespace(id=app_id, account_id=account_id)

    async def get_section(self, section_id: str, app_id: str) -> Any:
        return SimpleNamespace(id=section_id)

    async def transformer_for(self, section_id: str) -> Any:
        return SimpleNamespace(transform=LENS)

    async def section_workflow_ids(self, section_id: str) -> list[str]:
        return ["wf_1"]

    async def section_runs(
        self, workflow_ids: list[str], *, limit: int, before: Any = None
    ) -> tuple[list[Any], int, int]:
        self.section_runs_calls.append({"before": before, "limit": limit})
        newest_first = sorted(self._runs, key=lambda r: (r.started_at, r.run_id), reverse=True)
        if before is not None:
            at, run_id = before
            newest_first = [
                r
                for r in newest_first
                if (r.started_at, r.run_id) < (at, run_id)
            ]
        return newest_first[:limit], len(self._runs), 0

    async def stage_counts(self, workflow_ids: list[str]) -> dict[str, int]:
        self.stage_count_calls += 1
        return {"screen": len(self._runs)}

    async def section_run(
        self, run_id: str, *, workflow_ids: list[str], account_id: str
    ) -> Any:
        return next((r for r in self._runs if r.run_id == run_id), None)


def _service(repo: FakeRepo) -> WorkflowAppService:
    return WorkflowAppService(repo)  # type: ignore[arg-type]


async def test_a_full_page_hands_back_a_cursor_that_fetches_the_next() -> None:
    runs = [_run(i) for i in range(SECTION_ROW_LIMIT + 5)]
    service = _service(FakeRepo(runs))

    first = await service.section_rows_page(
        "papp_1", "pasec_1", account_id="acct_1", cursor=None
    )

    assert len(first.rows) == SECTION_ROW_LIMIT
    assert first.next_cursor is not None

    second = await service.section_rows_page(
        "papp_1", "pasec_1", account_id="acct_1", cursor=first.next_cursor
    )

    assert len(second.rows) == 5
    assert second.next_cursor is None, "history exhausted"
    # No overlap and no gap — the property offset pagination cannot keep while
    # runs keep arriving.
    assert {r.ref for r in first.rows} & {r.ref for r in second.rows} == set()
    assert len({r.ref for r in first.rows} | {r.ref for r in second.rows}) == len(runs)


async def test_pagination_never_recomputes_tiles() -> None:
    """The user's point in choosing this API split: fetching page 2 must not
    pay for the dashboard again."""
    repo = FakeRepo([_run(i) for i in range(3)])

    await _service(repo).section_rows_page(
        "papp_1", "pasec_1", account_id="acct_1", cursor=None
    )

    assert repo.stage_count_calls == 0


async def test_every_row_carries_an_opaque_ref_for_expand() -> None:
    repo = FakeRepo([_run(1)])

    page = await _service(repo).section_rows_page(
        "papp_1", "pasec_1", account_id="acct_1", cursor=None
    )

    assert page.rows[0].ref == "run_0001"


async def test_expand_returns_the_full_timeline_with_upcoming_milestones() -> None:
    repo = FakeRepo([_run(1, steps={"screen": "completed"})])

    detail = await _service(repo).section_row_detail(
        "papp_1", "pasec_1", "run_0001", account_id="acct_1"
    )

    assert detail.record.subject == "Ravi"
    assert [(e.label, e.state) for e in detail.timeline] == [
        ("Screening done", "done"),
        ("Offer sent", "upcoming"),
    ]
    assert detail.timeline[0].at is not None


async def test_expanding_a_row_from_another_section_is_not_found() -> None:
    repo = FakeRepo([_run(1)])

    with pytest.raises(SectionNotFoundError):
        await _service(repo).section_row_detail(
            "papp_1", "pasec_1", "run_9999", account_id="acct_1"
        )


def test_a_cursor_round_trips_and_garbage_is_refused() -> None:
    from repkate_backend.modules.workflow_app_service.service import _encode_cursor

    at = datetime(2026, 8, 15, 12, 30, tzinfo=UTC)
    assert decode_cursor(_encode_cursor(at, "run_42")) == (at, "run_42")
    assert decode_cursor("not-a-cursor") is None
    assert decode_cursor("2026-08-15T12:30:00+00:00~") is None
    assert decode_cursor("garbage~run_42") is None
