"""Notion provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import NotionConnection

PROVIDER = ProviderManifest(
    name="notion",
    display_name="Notion",
    category="connector",
    runner="native",
    connection=NotionConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/notion.svg",
    base_url="https://api.notion.com/v1",
    allowed_hosts=("api.notion.com",),
)
