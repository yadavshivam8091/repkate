"""Gmail provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import GmailConnection

PROVIDER = ProviderManifest(
    name="gmail",
    display_name="Gmail",
    category="connector",
    runner="mcp",
    connection=GmailConnection().to_spec(),
    capability_modules=("functions",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/gmail.svg",
    base_url="https://gmail.googleapis.com",
    allowed_hosts=("gmail.googleapis.com",),
)
