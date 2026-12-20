"""Zoho Inventory native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, PermanentError

from ...base import capability
from .._http import request_object, required_string
from .connection import ZohoInventoryConnection
from .models import CreateSalesOrderIn, CreateSalesOrderOut


class ZohoInventoryConnector:
    category = "connector"
    name = "zoho_inventory"
    connection = ZohoInventoryConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create a sales order in Zoho Inventory.",
            use_for=["Record an approved order before fulfilment or invoicing"],
            not_for=["Ship an order", "Create a purchase order"],
        ),
        tags=["zoho", "inventory", "order", "fulfilment"],
    )
    async def create_sales_order(self, params: CreateSalesOrderIn, ctx: Any) -> CreateSalesOrderOut:
        body: dict[str, Any] = {
            "customer_id": params.customer_id,
            "line_items": [item.model_dump(exclude_none=True) for item in params.line_items],
        }
        if params.reference_number:
            body["reference_number"] = params.reference_number
        if params.notes:
            body["notes"] = params.notes
        value = await request_object(
            ctx,
            "zoho_inventory",
            ConnectorHttpRequest(
                method="POST",
                path="/salesorders",
                query={"organization_id": params.organization_id},
                json_body=body,
                side_effecting=True,
            ),
        )
        order = value.get("salesorder")
        if not isinstance(order, dict):
            raise PermanentError("zoho_inventory response is missing salesorder")
        return CreateSalesOrderOut(
            salesorder_id=required_string("zoho_inventory", order, "salesorder_id"),
            salesorder_number=order.get("salesorder_number")
            if isinstance(order.get("salesorder_number"), str)
            else None,
            status=order.get("status") if isinstance(order.get("status"), str) else None,
        )
