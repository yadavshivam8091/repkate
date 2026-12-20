"""A section whose lens has a `store` half reads rows from the store; without
one, run projection stands (INTERFACE_SPEC_V2 §3, §10)."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_app_service.exceptions import UnrecognisedCursorError
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService
from repkate_backend.modules.workflow_app_service.spec.contracts import StoreLocation
from repkate_backend.modules.workflow_app_service.store.ports import StoreRow, StoreUnavailable

RUN_LENS = {"out": {"subject": "{{$.inputs.name}}", "stages": [], "fields": {}}, "in": {"actions": {}}}
STORE_LENS = {
    **RUN_LENS,
    "store": {
        "location": {"connector": "google_sheets", "params": {"spreadsheet_id": "1abc", "sheet_id": "0"}},
        "key": "Lead",
        "columns": {"phone": "Phone", "source": "Source"},
        "stage": "Stage",
    },
}


class FakeRepo:
    def __init__(self, lens: dict[str, Any]) -> None:
        self._lens = lens
        self.run_reads = 0

    async def get_app(self, app_id: str, account_id: str) -> Any:
        return SimpleNamespace(id=app_id, account_id=account_id)

    async def get_section(self, section_id: str, app_id: str) -> Any:
        return SimpleNamespace(id=section_id)

    async def transformer_for(self, section_id: str) -> Any:
        return SimpleNamespace(transform=self._lens)

    async def section_workflow_ids(self, section_id: str) -> list[str]:
        return ["wf_1"]

    async def section_runs(self, workflow_ids: list[str], *, limit: int, before: Any = None) -> Any:
        self.run_reads += 1
        run = SimpleNamespace(
            run_id="run_1", status="completed", inputs={"name": "Ravi"}, outputs={},
            step_status={}, started_at=datetime(2026, 8, 1, tzinfo=UTC), finished_at=None,
        )
        return [run], 1, 0


class FakeStore:
    def __init__(self, rows: list[StoreRow] | None = None, *, fail: str | None = None) -> None:
        self._rows = rows or []
        self._fail = fail
        self.calls: list[dict[str, Any]] = []

    async def list_rows(
        self, location: StoreLocation, *, account_id: str, cursor: str | None, limit: int
    ) -> tuple[list[StoreRow], str | None]:
        self.calls.append({"location": location, "account_id": account_id, "cursor": cursor})
        if self._fail:
            raise StoreUnavailable(self._fail)
        return self._rows, "7"


ROWS = [
    StoreRow(key="2", fields={"lead": "Asha", "PHONE": "98", "Source": "Web", "stage": "New lead"}),
    StoreRow(key="3", fields={"Lead": "", "Phone": "99", "Source": "WhatsApp", "Stage": "Won"}),
]


async def test_a_store_lens_reads_the_store_and_matches_columns_loosely() -> None:
    store = FakeStore(ROWS)
    repo = FakeRepo(STORE_LENS)

    page = await WorkflowAppService(repo, store=store).section_rows_page(  # type: ignore[arg-type]
        "papp_1", "pasec_1", account_id="acct_1", cursor=None
    )

    # Rows come from the store; the single run read only annotates which of
    # them still want a person, never where a row came from.
    assert repo.run_reads == 1
    assert store.calls[0]["account_id"] == "acct_1"
    assert store.calls[0]["location"].params == {"spreadsheet_id": "1abc", "sheet_id": "0"}
    first, second = page.rows
    assert (first.ref, first.subject, first.stage, first.state) == ("2", "Asha", "New lead", "ok")
    assert first.fields == {"phone": "98", "source": "Web"}
    assert second.subject == "3", "a blank subject column falls back to the row key"
    assert page.next_cursor == "7"


async def test_the_store_cursor_is_passed_through_and_garbage_is_refused() -> None:
    store = FakeStore(ROWS)
    service = WorkflowAppService(FakeRepo(STORE_LENS), store=store)  # type: ignore[arg-type]

    await service.section_rows_page("papp_1", "pasec_1", account_id="acct_1", cursor="7")
    assert store.calls[-1]["cursor"] == "7"

    with pytest.raises(UnrecognisedCursorError):
        await service.section_rows_page("papp_1", "pasec_1", account_id="acct_1", cursor="2026~run")


async def test_a_store_that_cannot_be_read_is_an_empty_page_not_an_error() -> None:
    service = WorkflowAppService(  # type: ignore[arg-type]
        FakeRepo(STORE_LENS), store=FakeStore(fail="Google Sheets didn't answer")
    )

    page = await service.section_rows_page("papp_1", "pasec_1", account_id="acct_1", cursor=None)

    assert page.rows == [] and page.next_cursor is None


async def test_without_a_store_half_runs_are_projected_as_before() -> None:
    store = FakeStore(ROWS)
    repo = FakeRepo(RUN_LENS)

    page = await WorkflowAppService(repo, store=store).section_rows_page(  # type: ignore[arg-type]
        "papp_1", "pasec_1", account_id="acct_1", cursor=None
    )

    assert store.calls == [] and repo.run_reads == 1
    assert page.rows[0].subject == "Ravi"
    with pytest.raises(UnrecognisedCursorError):
        await WorkflowAppService(repo, store=store).section_rows_page(  # type: ignore[arg-type]
            "papp_1", "pasec_1", account_id="acct_1", cursor="garbage"
        )


async def test_a_store_lens_with_no_adapter_wired_falls_back_to_runs() -> None:
    repo = FakeRepo(STORE_LENS)

    page = await WorkflowAppService(repo).section_rows_page(  # type: ignore[arg-type]
        "papp_1", "pasec_1", account_id="acct_1", cursor=None
    )

    assert repo.run_reads == 1 and page.rows[0].subject == "Ravi"
