"""Tag the catalog actions that read and write a storage section's rows.

`store` metadata on an action is what makes the product-app store adapter
generic: it names the action's role and maps the generic contract
(location / row.key / row.values) onto that action's own input and output
names. The shape is documented in workflow_app_service/store/adapter.py.

Idempotent — re-running writes the same values. Add a connector here, not in code.

Usage:
    uv run python scripts/seed_capability_store.py
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import select

from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory
from repkate_backend.modules.workflow_service.catalog.models import CapabilityProviderAction

STORE_ROLES: dict[str, dict[str, Any]] = {
    # Google Sheets — a plain sheet: the row number is the key, header names are the columns.
    # `key_stable: False` — the key is the row NUMBER, a position: delete or
    # insert a row above and every row below is renumbered, so a key kept
    # elsewhere would silently point at a different record. Nothing may link on it.
    "connector.google_sheets.get-many-rows": {
        "role": "list_rows",
        "location": ["spreadsheet_id", "sheet_id"],
        "fixed": {"first_row_headers": True},
        "rows": "rows",
        "key": "row",
        "fields": "values",
        "key_stable": False,
    },
    # The one-row writer the builder reaches for most often; same sheet, same columns.
    "connector.google_sheets.insert_row": {
        "role": "add_row",
        "location": ["spreadsheet_id", "sheet_id"],
        "params": {"row.values": "values"},
        "fixed": {"first_row_headers": True},
    },
    "connector.google_sheets.find-or-create-row": {
        "role": "add_row",
        "location": ["spreadsheet_id", "sheet_id"],
        "params": {"row.values": "values"},
        "fixed": {"first_row_headers": True},
    },
    "connector.google_sheets.google-sheets-insert-multiple-rows": {
        "role": "add_row",
        "params": {"rows.values": "values"},
        "fixed": {"input_type": "column_names", "header_row": 1},
    },
    "connector.google_sheets.update_row": {
        "role": "update_row",
        "params": {"row.key": "row_id", "row.values": "values"},
        "fixed": {"first_row_headers": True},
        "key": "row",
    },
    # Google Sheets — finders: the workflow names the sheet, these turn the name into an id.
    "connector.google_sheets.find_spreadsheets": {
        "role": "find",
        "for": "spreadsheet_id",
        "name": "spreadsheet_name",
        "thing": "sheet",
        "params": {"name": "spreadsheet_name"},
        "fixed": {"exact_match": True},
        "id": "spreadsheets.0.id",
    },
    "connector.google_sheets.find-worksheet": {
        "role": "find",
        "for": "sheet_id",
        "name": "worksheet_title",
        "thing": "tab",
        "params": {"name": "title"},
        "fixed": {"exact_match": True},
        "id": "worksheets.0.sheetId",
    },
    "connector.google_sheets.find-or-create-worksheet": {
        "role": "find",
        "for": "sheet_id",
        "name": "worksheet_title",
        "thing": "tab",
        "params": {"name": "title"},
        "id": "worksheet.sheetId",
        "creates": True,
    },
    # Airtable — records carry their own id; writes name the base/table differently from reads.
    # `key_stable: True` — the key is an identity the store itself assigns and
    # hands back on every read and write (`records[].id`); it belongs to the
    # record, not to where the record sits, so a child row may hold it.
    "connector.airtable.list_records": {
        "role": "list_rows",
        "location": ["base_id", "table_id_or_name"],
        "fixed": {"max_records": 1000},
        "rows": "records",
        "key": "id",
        "fields": "fields",
        "key_stable": True,
    },
    "connector.airtable.get_record": {
        "role": "get_row",
        "params": {"row.key": "record_id"},
        "key": "id",
        "fields": "fields",
    },
    "connector.airtable.airtable_create_record": {
        "role": "add_row",
        "params": {
            "location.base_id": "base",
            "location.table_id_or_name": "table_id",
            "row.values": "fields",
        },
        "key": "id",
        "fields": "fields",
    },
    "connector.airtable.airtable_find_base": {
        "role": "find",
        "for": "base_id",
        "name": "base_name",
        "thing": "base",
        "params": {"name": "base_name"},
        "id": "bases.0.id",
    },
    "connector.airtable.airtable_find_table": {
        "role": "find",
        "for": "table_id_or_name",
        "name": "table_name",
        "thing": "table",
        "params": {"name": "table_name", "location.base_id": "base"},
        "id": "id",
    },
    "connector.airtable.airtable_update_record": {
        "role": "update_row",
        "params": {
            "location.base_id": "base",
            "location.table_id_or_name": "table_id",
            "row.key": "record_id",
            "row.values": "fields",
        },
        "key": "id",
        "fields": "fields",
    },
}


async def main() -> None:
    engine = create_engine(get_settings())
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session, session.begin():
            rows = (
                await session.scalars(
                    select(CapabilityProviderAction).where(
                        CapabilityProviderAction.capability_ref.in_(STORE_ROLES)
                    )
                )
            ).all()
            for row in rows:
                row.store = STORE_ROLES[row.capability_ref]
            missing = set(STORE_ROLES) - {row.capability_ref for row in rows}
        print(f"tagged {len(rows)} store actions" + (f"; not in catalog: {sorted(missing)}" if missing else ""))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
