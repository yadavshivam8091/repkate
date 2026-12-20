"""HubSpot CRM provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import HubSpotConnection

PROVIDER = ProviderManifest(
    name="hubspot",
    display_name="HubSpot",
    category="connector",
    runner="native",
    connection=HubSpotConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/hubspot.svg",
    base_url="https://api.hubapi.com",
    allowed_hosts=("api.hubapi.com",),
)
