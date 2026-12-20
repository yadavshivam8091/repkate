"""One generic store adapter; Google Sheets and Airtable differ only in metadata.

Every provider fact here is DATA (the seeded `store` metadata), so the same
adapter code is exercised twice with different tables and no provider branch.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from scripts.seed_capability_store import STORE_ROLES

from repkate_backend.modules.workflow_app_service.spec.contracts import StoreLocation
from repkate_backend.modules.workflow_app_service.store.adapter import CatalogStoreAdapter
from repkate_backend.modules.workflow_app_service.store.cache import RowsCache
from repkate_backend.modules.workflow_app_service.store.derive import derive_store
from repkate_backend.modules.workflow_app_service.store.ports import StoreUnavailable

SHEET = StoreLocation(connector="google_sheets", params={"spreadsheet_id": "1abc", "sheet_id": "0"})
TABLE = StoreLocation(connector="airtable", params={"base_id": "appX", "table_id_or_name": "Leads"})


def _entry(ref: str) -> Any:
    provider = ref.split(".")[1]
    return SimpleNamespace(
        capability_ref=ref,
        provider=provider,
        display_name=provider.replace("_", " ").title(),
        store=STORE_ROLES.get(ref),
    )


class FakeCatalog:
    """The seeded catalog, as `provider_actions` / `get_action` hand it out."""

    def __init__(self, refs: list[str] | None = None) -> None:
        self._entries = [_entry(ref) for ref in (refs or list(STORE_ROLES))]

    async def provider_actions(self, provider: str) -> list[Any]:
        return [e for e in self._entries if e.provider == provider]

    async def get_action(self, capability_ref: str) -> Any | None:
        return next((e for e in self._entries if e.capability_ref == capability_ref), None)


class FakeConnections:
    def __init__(self, ids: dict[str, str]) -> None:
        self._ids = ids

    async def connection_ids(self, account_id: str) -> dict[str, str]:
        return self._ids


class FakeConnector:
    """The connector service's `/v1/execute`, recording every call."""

    def __init__(self, responses: list[dict[str, Any] | None]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def call(self, capability_ref: str, **kwargs: Any) -> dict[str, Any] | None:
        self.calls.append({"capability_ref": capability_ref, **kwargs})
        return self._responses.pop(0) if self._responses else None


def _adapter(connector: FakeConnector, *, connected: bool = True) -> CatalogStoreAdapter:
    ids = {"google_sheets": "conn_gs", "airtable": "conn_at"} if connected else {}
    return CatalogStoreAdapter(
        catalog=FakeCatalog(), connections=FakeConnections(ids), connector=connector
    )


def _ok(output: dict[str, Any]) -> dict[str, Any]:
    return {"status": "ok", "output": output}


# ── list_rows: param mapping + output normalisation, both providers ─────────


async def test_sheets_list_rows_maps_location_and_reads_row_number_as_key() -> None:
    connector = FakeConnector(
        [_ok({"rows": [{"row": 2, "values": {"Lead": "Asha", "Stage": "New"}}]})]
    )

    rows, next_cursor = await _adapter(connector).list_rows(
        SHEET, account_id="acct_1", cursor=None, limit=50
    )

    call = connector.calls[0]
    assert call["capability_ref"] == "connector.google_sheets.get-many-rows"
    assert call["connection_id"] == "conn_gs"
    assert call["input"] == {"spreadsheet_id": "1abc", "sheet_id": "0", "first_row_headers": True}
    assert [(r.key, r.fields) for r in rows] == [("2", {"Lead": "Asha", "Stage": "New"})]
    assert next_cursor is None


async def test_airtable_list_rows_reads_records_with_their_ids() -> None:
    connector = FakeConnector(
        [_ok({"records": [{"id": "rec1", "fields": {"Name": "Asha"}, "createdTime": "…"}]})]
    )

    rows, _ = await _adapter(connector).list_rows(TABLE, account_id="acct_1", cursor=None, limit=50)

    assert connector.calls[0]["capability_ref"] == "connector.airtable.list_records"
    assert connector.calls[0]["input"] == {
        "base_id": "appX",
        "table_id_or_name": "Leads",
        "max_records": 1000,
    }
    assert [(r.key, r.fields) for r in rows] == [("rec1", {"Name": "Asha"})]


async def test_paging_slices_one_cached_read_with_an_opaque_offset_cursor() -> None:
    connector = FakeConnector(
        [_ok({"rows": [{"row": i, "values": {"Lead": f"L{i}"}} for i in range(2, 7)]})]
    )
    adapter = _adapter(connector)

    first, cursor = await adapter.list_rows(SHEET, account_id="acct_1", cursor=None, limit=2)
    second, cursor2 = await adapter.list_rows(SHEET, account_id="acct_1", cursor=cursor, limit=2)
    third, cursor3 = await adapter.list_rows(SHEET, account_id="acct_1", cursor=cursor2, limit=2)

    assert [r.key for r in first] == ["2", "3"] and cursor == "2"
    assert [r.key for r in second] == ["4", "5"] and cursor2 == "4"
    assert [r.key for r in third] == ["6"] and cursor3 is None
    assert len(connector.calls) == 1, "three pages, one read of the store"


# ── writes: the same generic call, different input names per action ─────────


async def test_airtable_writes_rename_location_params_and_wrap_nothing() -> None:
    connector = FakeConnector([_ok({"id": "rec9", "fields": {"Name": "Ravi"}}), _ok({"id": "rec9", "fields": {"Stage": "Won"}})])
    adapter = _adapter(connector)

    key = await adapter.add_row(TABLE, {"Name": "Ravi"}, account_id="acct_1")
    updated = await adapter.update_row(TABLE, "rec9", {"Stage": "Won"}, account_id="acct_1")

    assert key == "rec9"
    assert connector.calls[0]["capability_ref"] == "connector.airtable.airtable_create_record"
    assert connector.calls[0]["input"] == {"base": "appX", "table_id": "Leads", "fields": {"Name": "Ravi"}}
    assert connector.calls[1]["input"] == {
        "base": "appX",
        "table_id": "Leads",
        "record_id": "rec9",
        "fields": {"Stage": "Won"},
    }
    assert updated is not None and updated.fields == {"Stage": "Won"}


async def test_sheets_writes_send_one_row_and_row_numbers_as_numbers() -> None:
    connector = FakeConnector([_ok({"updates": {"updatedRows": 1}}), _ok({"row": 4})])
    adapter = _adapter(connector)

    await adapter.add_row(SHEET, {"Lead": "Ravi"}, account_id="acct_1")
    await adapter.update_row(SHEET, "4", {"Stage": "Won"}, account_id="acct_1")

    # `insert_row` adds ONE row, so the values go unwrapped; the multi-row
    # action is the one that takes a list.
    assert connector.calls[0]["input"] == {
        "spreadsheet_id": "1abc",
        "sheet_id": "0",
        "first_row_headers": True,
        "values": {"Lead": "Ravi"},
    }
    assert connector.calls[1]["input"]["row_id"] == 4
    assert connector.calls[1]["input"]["values"] == {"Stage": "Won"}


async def test_a_write_refreshes_the_cached_rows() -> None:
    connector = FakeConnector(
        [_ok({"rows": [{"row": 2, "values": {}}]}), _ok({"row": 2}), _ok({"rows": []})]
    )
    adapter = _adapter(connector)

    await adapter.list_rows(SHEET, account_id="acct_1", cursor=None, limit=50)
    await adapter.update_row(SHEET, "2", {"Stage": "Won"}, account_id="acct_1")
    rows, _ = await adapter.list_rows(SHEET, account_id="acct_1", cursor=None, limit=50)

    assert rows == [] and len(connector.calls) == 3


async def test_get_row_falls_back_to_the_list_when_the_store_has_no_read_one() -> None:
    connector = FakeConnector(
        [_ok({"rows": [{"row": 2, "values": {"Lead": "Asha"}}, {"row": 3, "values": {"Lead": "Ravi"}}]})]
    )

    row = await _adapter(connector).get_row(SHEET, "3", account_id="acct_1")

    assert row is not None and row.fields == {"Lead": "Ravi"}
    assert connector.calls[0]["capability_ref"] == "connector.google_sheets.get-many-rows"


# ── failures are plain sentences ────────────────────────────────────────────


async def test_a_refusal_from_the_provider_becomes_a_plain_sentence() -> None:
    connector = FakeConnector([None])  # the client returns None on any non-200

    with pytest.raises(StoreUnavailable, match="^Google Sheets didn't answer$"):
        await _adapter(connector).list_rows(SHEET, account_id="acct_1", cursor=None, limit=50)


async def test_an_error_body_is_a_refusal_too() -> None:
    connector = FakeConnector([{"status": "error", "kind": "permanent", "message": "{...}"}])

    with pytest.raises(StoreUnavailable, match="didn't answer"):
        await _adapter(connector).list_rows(TABLE, account_id="acct_1", cursor=None, limit=50)


async def test_not_connected_is_said_before_anything_is_called() -> None:
    connector = FakeConnector([])

    with pytest.raises(StoreUnavailable, match="^Airtable isn't connected$"):
        await _adapter(connector, connected=False).list_rows(
            TABLE, account_id="acct_1", cursor=None, limit=50
        )
    assert connector.calls == []


async def test_a_connector_without_a_list_role_is_refused_plainly() -> None:
    adapter = CatalogStoreAdapter(
        catalog=FakeCatalog(["connector.google_sheets.update_row"]),
        connections=FakeConnections({"google_sheets": "conn_gs"}),
        connector=FakeConnector([]),
    )

    with pytest.raises(StoreUnavailable, match="^Google Sheets has no way to list rows$"):
        await adapter.list_rows(SHEET, account_id="acct_1", cursor=None, limit=50)


def test_the_cache_expires() -> None:
    cache = RowsCache(ttl_sec=-1)
    cache.set(SHEET, [])
    assert cache.get(SHEET) is None


# ── design time: the store half comes from the part's workflow_json ─────────

SPEC = {
    "entity_label": "Lead",
    "controls": {"filters": [{"kind": "stage", "label": "Stage", "field": None}]},
    "collection": {
        "variant": "table",
        "columns": [
            {"kind": "subject", "name": "subject", "label": "Lead"},
            {"kind": "phone", "name": "phone", "label": "Phone"},
            {"kind": "field", "name": "source", "label": "Source"},
            {"kind": "state", "name": "state", "label": "Status"},
        ],
    },
    "planned": {"stages": ["New lead", "Won"], "intake": "WhatsApp"},
}


def _workflow(ref: str, inputs: dict[str, Any]) -> dict[str, Any]:
    return {
        "steps": [
            {"id": "t", "capabilityRef": "connector.whatsapp.new_message", "input": {}},
            {"id": "s", "capabilityRef": ref, "input": inputs},
        ]
    }


async def test_a_sheets_storage_step_yields_the_store_half() -> None:
    workflow = _workflow(
        "connector.google_sheets.google-sheets-insert-multiple-rows",
        {"spreadsheet_id": "1abc", "sheet_id": 0, "values": [["x"]], "header_row": 1},
    )

    store = await derive_store(workflow, SPEC, catalog=FakeCatalog())

    assert store is not None
    assert store.location == SHEET
    assert store.key == "Lead"
    assert store.columns == {"phone": "Phone", "source": "Source"}
    assert store.stage == "Stage"


async def test_an_airtable_write_step_is_read_back_through_the_list_action_names() -> None:
    workflow = _workflow(
        "connector.airtable.airtable_create_record",
        {"base": "appX", "table_id": "Leads", "fields": {}},
    )

    store = await derive_store(workflow, SPEC, catalog=FakeCatalog())

    assert store is not None and store.location == TABLE


async def test_a_blank_or_templated_location_means_no_store_half() -> None:
    blank = _workflow(
        "connector.google_sheets.google-sheets-insert-multiple-rows",
        {"spreadsheet_id": "", "sheet_id": ""},
    )
    templated = _workflow(
        "connector.google_sheets.google-sheets-insert-multiple-rows",
        {"spreadsheet_id": "{{$.inputs.sheet}}", "sheet_id": "0"},
    )
    none = _workflow("connector.gmail.send_email", {"to": "a@b.c"})

    assert await derive_store(blank, SPEC, catalog=FakeCatalog()) is None
    assert await derive_store(templated, SPEC, catalog=FakeCatalog()) is None
    assert await derive_store(none, SPEC, catalog=FakeCatalog()) is None


async def test_without_planned_stages_no_stage_column_is_assumed() -> None:
    spec = {**SPEC, "planned": {"stages": []}, "controls": None}
    workflow = _workflow(
        "connector.google_sheets.google-sheets-insert-multiple-rows",
        {"spreadsheet_id": "1abc", "sheet_id": "0"},
    )

    store = await derive_store(workflow, spec, catalog=FakeCatalog())

    assert store is not None and store.stage is None


# ── a store named, not pinned: the workflow finds the sheet by name ─────────

NAMED = StoreLocation(
    connector="google_sheets",
    names={"spreadsheet_name": "Customer Complaints", "worksheet_title": "Complaint list"},
)

_FIND_SHEET = "{{$.steps.find_spreadsheet.output.spreadsheets[0].id}}"
_FIND_TAB = "{{$.steps.complaint_list_worksheet.output.worksheet.sheetId}}"


def _named_workflow() -> dict[str, Any]:
    """The shape every builder-made app actually has."""
    return {
        "steps": [
            {"id": "find_spreadsheet", "capabilityRef": "connector.google_sheets.find_spreadsheets",
             "input": {"spreadsheet_name": "Customer Complaints", "exact_match": True}},
            {"id": "complaint_list_worksheet",
             "capabilityRef": "connector.google_sheets.find-or-create-worksheet",
             "input": {"title": "Complaint list", "spreadsheet_id": _FIND_SHEET}},
            {"id": "rows", "capabilityRef": "connector.google_sheets.get-many-rows",
             "input": {"spreadsheet_id": _FIND_SHEET, "sheet_id": _FIND_TAB,
                       "first_row_headers": True}},
        ]
    }


async def test_a_reference_is_followed_to_the_name_the_finder_step_searched_for() -> None:
    store = await derive_store(_named_workflow(), SPEC, catalog=FakeCatalog())

    assert store is not None
    assert store.location.params == {}
    assert store.location.names == {
        "spreadsheet_name": "Customer Complaints",
        "worksheet_title": "Complaint list",
    }


async def test_a_reference_to_a_step_that_is_not_a_finder_still_means_no_store() -> None:
    workflow = _named_workflow()
    workflow["steps"][0]["capabilityRef"] = "connector.gmail.send_email"

    assert await derive_store(workflow, SPEC, catalog=FakeCatalog()) is None


def test_every_seeded_find_action_says_what_it_fills_and_where_the_id_is() -> None:
    finds = {ref: m for ref, m in STORE_ROLES.items() if m["role"] == "find"}

    assert "connector.google_sheets.find_spreadsheets" in finds
    assert "connector.airtable.airtable_find_base" in finds
    for ref, meta in finds.items():
        assert {"for", "name", "thing", "id"} <= set(meta), ref
        assert "name" in (meta.get("params") or {}), ref


async def test_names_are_resolved_to_ids_by_the_tagged_find_actions_then_cached() -> None:
    connector = FakeConnector([
        _ok({"found": True, "spreadsheets": [{"id": "1abc", "name": "Customer Complaints"}]}),
        _ok({"found": True, "worksheets": [{"title": "Complaint list", "sheetId": 77}]}),
        _ok({"rows": [{"row": 2, "values": {"Lead": "Asha"}}]}),
        _ok({"rows": []}),
    ])
    adapter = _adapter(connector)

    rows, _ = await adapter.list_rows(NAMED, account_id="acct_1", cursor=None, limit=50)
    adapter._cache.invalidate(NAMED)  # rows expire; the resolution should not
    await adapter.list_rows(NAMED, account_id="acct_1", cursor=None, limit=50)

    assert [(r.key, r.fields) for r in rows] == [("2", {"Lead": "Asha"})]
    assert [c["capability_ref"] for c in connector.calls] == [
        "connector.google_sheets.find_spreadsheets",
        "connector.google_sheets.find-worksheet",
        "connector.google_sheets.get-many-rows",
        "connector.google_sheets.get-many-rows",
    ]
    assert connector.calls[0]["input"] == {
        "spreadsheet_name": "Customer Complaints", "exact_match": True
    }
    assert connector.calls[1]["input"] == {
        "spreadsheet_id": "1abc", "title": "Complaint list", "exact_match": True
    }
    assert connector.calls[2]["input"] == {
        "spreadsheet_id": "1abc", "sheet_id": "77", "first_row_headers": True
    }


async def test_a_store_nobody_can_find_is_said_in_plain_words() -> None:
    connector = FakeConnector([_ok({"found": False, "spreadsheets": []})])

    with pytest.raises(StoreUnavailable, match="^Couldn't find a sheet called 'Customer Complaints'$"):
        await _adapter(connector).list_rows(NAMED, account_id="acct_1", cursor=None, limit=50)


async def test_a_pinned_store_never_calls_a_finder() -> None:
    connector = FakeConnector([_ok({"rows": []})])

    await _adapter(connector).list_rows(SHEET, account_id="acct_1", cursor=None, limit=50)

    assert [c["capability_ref"] for c in connector.calls] == ["connector.google_sheets.get-many-rows"]


def test_a_location_that_is_neither_pinned_nor_named_is_not_a_location() -> None:
    with pytest.raises(ValueError, match="params or names"):
        StoreLocation(connector="google_sheets")


async def test_key_stability_is_read_from_the_catalog_by_id_or_by_plain_words() -> None:
    """Whether a row key may be linked on is metadata, never a name in code —
    and the person's own words for a store find the same entry its id does."""
    adapter = _adapter(FakeConnector([]))

    assert await adapter.key_stable("airtable") is True
    assert await adapter.key_stable("google_sheets") is False
    assert await adapter.key_stable("Google Sheets") is False
    # A store the catalog says nothing about is a position, not an identity.
    assert await adapter.key_stable("something_else") is False
