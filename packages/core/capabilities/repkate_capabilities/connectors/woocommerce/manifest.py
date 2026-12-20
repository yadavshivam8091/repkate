"""WooCommerce provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import WooCommerceConnection

PROVIDER = ProviderManifest(
    name="woocommerce",
    display_name="WooCommerce",
    category="connector",
    runner="native",
    connection=WooCommerceConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/woocommerce.svg",
)
