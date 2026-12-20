"""Zoho CRM native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, PermanentError

from ...base import capability
from .._http import request_object, required_string
from .connection import ZohoCrmConnection
from .models import CreateLeadIn, CreateLeadOut


class ZohoCrmConnector:
    category = "connector"
    name = "zoho_crm"
    connection = ZohoCrmConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create a lead in Zoho CRM.",
            use_for=["Create a sales lead from an inbound order, email, or form"],
            not_for=["Update a lead", "Create a contact or deal"],
        ),
        tags=["zoho", "crm", "lead", "sales"],
    )
    async def create_lead(self, params: CreateLeadIn, ctx: Any) -> CreateLeadOut:
        lead: dict[str, Any] = {"Last_Name": params.last_name, **params.additional_fields}
        if params.company:
            lead["Company"] = params.company
        if params.email:
            lead["Email"] = params.email
        if params.phone:
            lead["Phone"] = params.phone
        value = await request_object(
            ctx,
            "zoho_crm",
            ConnectorHttpRequest(
                method="POST",
                path="/Leads",
                json_body={"data": [lead]},
                side_effecting=True,
            ),
        )
        record = _created_record(value, "zoho_crm")
        details = record.get("details")
        if not isinstance(details, dict):
            raise PermanentError("zoho_crm response is missing record details")
        return CreateLeadOut(
            lead_id=required_string("zoho_crm", details, "id"),
            status=required_string("zoho_crm", record, "status"),
            message=record.get("message") if isinstance(record.get("message"), str) else None,
        )


def _created_record(value: dict[str, Any], provider: str) -> dict[str, Any]:
    data = value.get("data")
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        raise PermanentError(f"{provider} response is missing created record data")
    return data[0]
