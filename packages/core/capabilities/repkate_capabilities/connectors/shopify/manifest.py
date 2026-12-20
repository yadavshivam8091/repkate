"""Shopify provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import ShopifyConnection

PROVIDER = ProviderManifest(
    name="shopify",
    display_name="Shopify",
    category="connector",
    runner="native",
    connection=ShopifyConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/shopify.svg",
)
