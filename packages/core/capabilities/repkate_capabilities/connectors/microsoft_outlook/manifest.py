"""Outlook provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import OutlookConnection

PROVIDER = ProviderManifest(
    name="outlook",
    display_name="Outlook / Microsoft 365",
    category="connector",
    runner="native",
    connection=OutlookConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/microsoftoutlook.svg",
    base_url="https://graph.microsoft.com/v1.0",
    allowed_hosts=("graph.microsoft.com",),
)
