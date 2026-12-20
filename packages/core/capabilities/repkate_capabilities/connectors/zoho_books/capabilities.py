"""Zoho Books native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, PermanentError

from ...base import capability
from .._http import request_object, required_string
from .connection import ZohoBooksConnection
from .models import CreateInvoiceIn, CreateInvoiceOut


class ZohoBooksConnector:
    category = "connector"
    name = "zoho_books"
    connection = ZohoBooksConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create a customer invoice in Zoho Books.",
            use_for=["Turn approved order or service data into an accounting invoice"],
            not_for=["Record a vendor bill", "Collect payment directly"],
        ),
        tags=["zoho", "books", "accounting", "invoice", "india"],
    )
    async def create_invoice(self, params: CreateInvoiceIn, ctx: Any) -> CreateInvoiceOut:
        body = {
            "customer_id": params.customer_id,
            "line_items": [item.model_dump(exclude_none=True) for item in params.line_items],
        }
        if params.reference_number:
            body["reference_number"] = params.reference_number
        if params.notes:
            body["notes"] = params.notes
        value = await request_object(
            ctx,
            "zoho_books",
            ConnectorHttpRequest(
                method="POST",
                path="/invoices",
                query={"organization_id": params.organization_id},
                json_body=body,
                side_effecting=True,
            ),
        )
        invoice = value.get("invoice")
        if not isinstance(invoice, dict):
            raise PermanentError("zoho_books response is missing invoice")
        return CreateInvoiceOut(
            invoice_id=required_string("zoho_books", invoice, "invoice_id"),
            invoice_number=invoice.get("invoice_number")
            if isinstance(invoice.get("invoice_number"), str)
            else None,
            status=invoice.get("status") if isinstance(invoice.get("status"), str) else None,
        )
