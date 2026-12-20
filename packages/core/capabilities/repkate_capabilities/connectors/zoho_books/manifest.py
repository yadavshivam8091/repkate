"""Zoho Books provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import ZohoBooksConnection

PROVIDER = ProviderManifest(
    name="zoho_books",
    display_name="Zoho Books",
    category="connector",
    runner="native",
    connection=ZohoBooksConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/zoho.svg",
    base_url="https://www.zohoapis.in/books/v3",
    allowed_hosts=("www.zohoapis.in",),
)
