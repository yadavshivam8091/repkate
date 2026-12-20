"""Zoho Inventory provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import ZohoInventoryConnection

PROVIDER = ProviderManifest(
    name="zoho_inventory",
    display_name="Zoho Inventory",
    category="connector",
    runner="native",
    connection=ZohoInventoryConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/zoho.svg",
    base_url="https://www.zohoapis.in/inventory/v1",
    allowed_hosts=("www.zohoapis.in",),
)
