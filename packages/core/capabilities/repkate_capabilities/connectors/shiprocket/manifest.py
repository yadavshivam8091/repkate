"""Shiprocket provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import ShiprocketConnection

PROVIDER = ProviderManifest(
    name="shiprocket",
    display_name="Shiprocket",
    category="connector",
    runner="native",
    connection=ShiprocketConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    base_url="https://apiv2.shiprocket.in",
    allowed_hosts=("apiv2.shiprocket.in",),
)
