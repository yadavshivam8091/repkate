"""Zoho CRM provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import ZohoCrmConnection

PROVIDER = ProviderManifest(
    name="zoho_crm",
    display_name="Zoho CRM",
    category="connector",
    runner="native",
    connection=ZohoCrmConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/zoho.svg",
    base_url="https://www.zohoapis.in/crm/v8",
    allowed_hosts=("www.zohoapis.in",),
)
