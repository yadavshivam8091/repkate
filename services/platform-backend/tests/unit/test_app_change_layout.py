"""Chat edits to one section's screen (INTERFACE_SPEC_V2 §5 "Later", phase 6).

Every op is applied to a copy and re-validated against the section's real
facts: it is written whole, or nothing is written and the refusal is in plain
words. A layout edit never reaches the columns, the transformer or the store.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_app_service.service import WorkflowAppService

LAYOUT: dict[str, Any] = {
    "root": "page",
    "elements": {
        "page": {"type": "Page", "children": ["top", "board", "breakdown"]},
        "top": {"type": "Row", "children": ["open", "won"]},
        "open": {"type": "Stat", "props": {"label": "Open", "source": "open"}},
        "won": {"type": "Stat", "props": {"label": "Won", "source": "open"}},
        "board": {"type": "Board", "props": {"source": "rows", "group": "stage", "card": ["subject"]}},
        "breakdown": {"type": "Breakdown", "props": {"label": "By owner", "source": "by_owner"}},
    },
}

SPEC: dict[str, Any] = {
    "grammar": "app.v1",
    "archetype": "tracker",
    "entity_label": "Complaint",
    "collection": {
        "variant": "table",
        "columns": [
            {"name": "subject", "label": "Complaint", "kind": "subject"},
            {"name": "handler", "label": "Handler", "kind": "person", "set_by": "person"},
            {"name": "status", "label": "Status", "kind": "badge"},
        ],
    },
    "sources": {
        "rows": {"kind": "records"},
        "open": {"kind": "aggregate", "fn": "count"},
        "by_owner": {"kind": "groups", "by": "handler"},
    },
    "layout": LAYOUT,
    "detail": {"fields": ["handler"]},
}

LENS: dict[str, Any] = {
    "out": {
        "subject": "{{$.trigger.complaint}}",
        "stages": [{"step": "open", "stage": "open", "label": "Open", "set_by": "person"}],
        "fields": {"handler": "{{$.inputs.handler}}", "status": "{{$.inputs.status}}"},
    },
    "in": {"actions": {}},
    "store": {
        "location": {"connector": "google_sheets", "params": {"spreadsheet_id": "1abc", "sheet_id": "0"}},
        "key": "Complaint",
        "columns": {"handler": "Handler", "status": "Status"},
        "stage": "Status",
    },
}


class FakeRepo:
    def __init__(self) -> None:
        self.spec = dict(SPEC)
        self.lens = dict(LENS)
        self.written: list[dict[str, Any]] = []

    async def get_app(self, app_id: str, account_id: str) -> Any:
        return SimpleNamespace(id=app_id, account_id=account_id, spec={})

    async def list_sections(self, app_id: str) -> list[tuple[Any, str | None]]:
        return [(SimpleNamespace(id="pasec_1", name="Complaints", spec=self.spec), "wf_1")]

    async def transformer_for(self, section_id: str) -> Any:
        return SimpleNamespace(transform=self.lens)

    async def update_section(self, section_id: str, app_id: str, **values: Any) -> Any:
        self.written.append(dict(values))
        if "spec" in values:
            self.spec = values["spec"]
        return SimpleNamespace(id=section_id)


def _service(repo: FakeRepo) -> WorkflowAppService:
    return WorkflowAppService(repo)  # type: ignore[arg-type]


async def _change(repo: FakeRepo, *ops: dict[str, Any]) -> dict[str, Any]:
    return await _service(repo).change_layout(
        "papp_1", "Complaints", list(ops), account_id="acct_1",
    )


def _order(repo: FakeRepo) -> list[str]:
    return repo.spec["layout"]["elements"]["page"]["children"]


@pytest.mark.asyncio
async def test_move_reorders_the_page() -> None:
    repo = FakeRepo()
    result = await _change(repo, {"op": "move", "element": "breakdown", "before": "board"})
    assert result["ok"] and result["layout"] == ["top", "breakdown", "board"]
    assert _order(repo) == ["top", "breakdown", "board"]


@pytest.mark.asyncio
async def test_set_changes_card_fields() -> None:
    repo = FakeRepo()
    result = await _change(repo, {"op": "set", "element": "board", "props": {"card": ["subject", "handler"]}})
    assert result["ok"]
    assert repo.spec["layout"]["elements"]["board"]["props"]["card"] == ["subject", "handler"]


@pytest.mark.asyncio
async def test_add_block_with_its_own_source() -> None:
    repo = FakeRepo()
    result = await _change(repo, {
        "op": "add", "id": "by_status", "after": "breakdown",
        "block": {"type": "Breakdown", "props": {"label": "By status", "source": "by_status", "as": "donut"}},
        "source": {"id": "by_status", "spec": {"kind": "groups", "by": "status"}},
    })
    assert result["ok"] and _order(repo)[-1] == "by_status"
    assert repo.spec["sources"]["by_status"] == {"kind": "groups", "by": "status", "where": []}


@pytest.mark.asyncio
async def test_remove_drops_the_block() -> None:
    repo = FakeRepo()
    result = await _change(repo, {"op": "remove", "element": "breakdown"})
    assert result["ok"] and "breakdown" not in repo.spec["layout"]["elements"]


@pytest.mark.asyncio
async def test_reorder_lists_the_children_anew() -> None:
    repo = FakeRepo()
    result = await _change(repo, {"op": "reorder", "container": "page", "order": ["board", "breakdown", "top"]})
    assert result["ok"] and _order(repo) == ["board", "breakdown", "top"]


@pytest.mark.asyncio
async def test_reorder_must_list_exactly_what_is_there() -> None:
    repo = FakeRepo()
    result = await _change(repo, {"op": "reorder", "container": "page", "order": ["board"]})
    assert not result["ok"] and not repo.written


@pytest.mark.asyncio
async def test_an_edit_that_would_break_the_screen_writes_nothing() -> None:
    repo = FakeRepo()
    before = dict(repo.spec["layout"])
    # A Board cannot be grouped by a subject field: the validator drops it.
    result = await _change(repo, {"op": "set", "element": "board", "props": {"group": "subject"}})
    assert not result["ok"]
    assert not repo.written and repo.spec["layout"] == before


@pytest.mark.asyncio
async def test_a_field_the_section_does_not_have_refuses_in_plain_words() -> None:
    repo = FakeRepo()
    result = await _change(repo, {
        "op": "add", "id": "by_profit", "after": "breakdown",
        "block": {"type": "Breakdown", "props": {"label": "Profit by region", "source": "by_profit"}},
        "source": {"id": "by_profit", "spec": {"kind": "groups", "by": "profit"}},
    })
    assert not result["ok"] and not repo.written
    assert result["reason"] == "There is nothing recorded for profit on a complaint, so that cannot be shown."
    assert "block" not in result["reason"] and "source" not in result["reason"]


@pytest.mark.asyncio
async def test_an_unknown_element_refuses_and_shows_what_is_there() -> None:
    repo = FakeRepo()
    result = await _change(repo, {"op": "move", "element": "chart", "before": "board"})
    assert not result["ok"] and not repo.written
    assert "chart" in result["reason"]
    assert any("breakdown · Breakdown" in line for line in result["screen"])


@pytest.mark.asyncio
async def test_a_section_that_is_not_in_the_app_refuses() -> None:
    repo = FakeRepo()
    result = await _service(repo).change_layout(
        "papp_1", "Invoices", [{"op": "remove", "element": "board"}], account_id="acct_1",
    )
    assert not result["ok"] and not repo.written
    assert "Invoices" in result["reason"]


@pytest.mark.asyncio
async def test_columns_and_transformer_are_untouched_by_an_edit() -> None:
    repo = FakeRepo()
    columns = [dict(c) for c in SPEC["collection"]["columns"]]
    await _change(repo, {"op": "move", "element": "breakdown", "before": "board"})
    assert repo.spec["collection"]["columns"] == columns
    assert repo.spec["entity_label"] == "Complaint"
    assert repo.lens == LENS
    assert list(repo.written[0]) == ["spec"]
