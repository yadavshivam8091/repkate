"""Google Contacts native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .._http import request_object, required_string
from .connection import GoogleContactsConnection
from .models import CreateContactIn, CreateContactOut


class GoogleContactsConnector:
    category = "connector"
    name = "google_contacts"
    connection = GoogleContactsConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create a contact in Google Contacts.",
            use_for=["Add a customer, candidate, or vendor contact from workflow data"],
            not_for=["Update an existing contact", "Send an email"],
        ),
        tags=["google", "contacts", "crm", "contact"],
    )
    async def create_contact(self, params: CreateContactIn, ctx: Any) -> CreateContactOut:
        body: dict[str, Any] = {
            "names": [{"givenName": params.given_name}],
        }
        if params.family_name:
            body["names"][0]["familyName"] = params.family_name
        if params.email:
            body["emailAddresses"] = [{"value": params.email}]
        if params.phone_number:
            body["phoneNumbers"] = [{"value": params.phone_number}]
        value = await request_object(
            ctx,
            "google_contacts",
            ConnectorHttpRequest(
                method="POST",
                path="/people:createContact",
                query={"personFields": "names,emailAddresses,phoneNumbers"},
                json_body=body,
                side_effecting=True,
            ),
        )
        names = value.get("names")
        name = names[0] if isinstance(names, list) and names and isinstance(names[0], dict) else {}
        return CreateContactOut(
            resource_name=required_string("google_contacts", value, "resourceName"),
            display_name=name.get("displayName")
            if isinstance(name.get("displayName"), str)
            else None,
        )
