"""HubSpot CRM native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .._http import request_object, required_string
from .connection import HubSpotConnection
from .models import CreateContactIn, CreateContactOut


class HubSpotConnector:
    category = "connector"
    name = "hubspot"
    connection = HubSpotConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create a contact in HubSpot CRM.",
            use_for=["Create a CRM contact from qualified workflow data"],
            not_for=["Create a deal", "Send an email"],
        ),
        tags=["hubspot", "crm", "contact", "sales"],
    )
    async def create_contact(self, params: CreateContactIn, ctx: Any) -> CreateContactOut:
        properties: dict[str, Any] = dict(params.additional_properties)
        if params.email:
            properties["email"] = params.email
        if params.first_name:
            properties["firstname"] = params.first_name
        if params.last_name:
            properties["lastname"] = params.last_name
        if params.phone:
            properties["phone"] = params.phone
        value = await request_object(
            ctx,
            "hubspot",
            ConnectorHttpRequest(
                method="POST",
                path="/crm/v3/objects/contacts",
                json_body={"properties": properties},
                side_effecting=True,
            ),
        )
        return CreateContactOut(
            contact_id=required_string("hubspot", value, "id"),
            created_at=value.get("createdAt") if isinstance(value.get("createdAt"), str) else None,
        )
