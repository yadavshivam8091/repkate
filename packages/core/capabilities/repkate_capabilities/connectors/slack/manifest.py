"""Slack provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import SlackConnection

PROVIDER = ProviderManifest(
    name="slack",
    display_name="Slack",
    category="connector",
    runner="native",
    connection=SlackConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/slack.svg",
    base_url="https://slack.com",
    allowed_hosts=("slack.com",),
)
