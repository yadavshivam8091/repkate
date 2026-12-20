"""Microsoft Excel native Microsoft Graph capabilities."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .._http import request_object
from .connection import MicrosoftExcelConnection
from .models import AddTableRowIn, AddTableRowOut


class MicrosoftExcelConnector:
    category = "connector"
    name = "microsoft_excel"
    connection = MicrosoftExcelConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Add one row to a named table in an Excel workbook.",
            use_for=["Record workflow output in an existing Excel table"],
            not_for=["Create a workbook", "Read arbitrary worksheet cells"],
        ),
        tags=["microsoft", "excel", "spreadsheet", "append"],
    )
    async def add_table_row(self, params: AddTableRowIn, ctx: Any) -> AddTableRowOut:
        value = await request_object(
            ctx,
            "microsoft_excel",
            ConnectorHttpRequest(
                method="POST",
                path=(
                    f"/me/drive/items/{quote(params.drive_item_id, safe='')}/workbook/tables/"
                    f"{quote(params.table_name, safe='')}/rows/add"
                ),
                json_body={"index": None, "values": [params.values]},
                side_effecting=True,
            ),
        )
        index = value.get("index")
        return AddTableRowOut(
            row_index=index if isinstance(index, int) else None,
            row_id=str(value["id"]) if value.get("id") is not None else None,
        )
