"""Google Sheets native HTTP capabilities."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .._http import request_object
from .connection import GoogleSheetsConnection
from .models import AppendValuesIn, AppendValuesOut


class GoogleSheetsConnector:
    category = "connector"
    name = "google_sheets"
    connection = GoogleSheetsConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Append rows to a Google Sheets range.",
            use_for=["Write workflow results to a spreadsheet"],
            not_for=["Read a spreadsheet", "Replace an entire sheet"],
        ),
        tags=["google", "sheets", "spreadsheet", "append"],
    )
    async def append_values(self, params: AppendValuesIn, ctx: Any) -> AppendValuesOut:
        encoded_range = quote(params.range, safe="!:$'()")
        value = await request_object(
            ctx,
            "google_sheets",
            ConnectorHttpRequest(
                method="POST",
                path=f"/spreadsheets/{params.spreadsheet_id}/values/{encoded_range}:append",
                query={"valueInputOption": params.value_input_option},
                json_body={"values": params.values},
                side_effecting=True,
            ),
        )
        updates = value.get("updates")
        updates = updates if isinstance(updates, dict) else {}
        return AppendValuesOut(
            spreadsheet_id=str(value.get("spreadsheetId") or params.spreadsheet_id),
            updated_range=updates.get("updatedRange")
            if isinstance(updates.get("updatedRange"), str)
            else None,
            updated_rows=int(updates.get("updatedRows") or 0),
        )
