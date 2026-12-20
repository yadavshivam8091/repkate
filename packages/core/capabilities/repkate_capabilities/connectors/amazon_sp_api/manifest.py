"""Amazon Selling Partner API provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import AmazonSpApiConnection

PROVIDER = ProviderManifest(
    name="amazon_sp_api",
    display_name="Amazon Selling Partner",
    category="connector",
    runner="native",
    connection=AmazonSpApiConnection().to_spec(),
    protocols={"request_response", "webhook", "poll"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/amazon.svg",
    base_url="https://sellingpartnerapi-eu.amazon.com",
    allowed_hosts=("sellingpartnerapi-eu.amazon.com",),
)
