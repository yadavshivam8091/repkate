"""Microsoft Teams provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import MicrosoftTeamsConnection

PROVIDER = ProviderManifest(
    name="microsoft_teams",
    display_name="Microsoft Teams",
    category="connector",
    runner="native",
    connection=MicrosoftTeamsConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/microsoftteams.svg",
    base_url="https://graph.microsoft.com/v1.0",
    allowed_hosts=("graph.microsoft.com",),
)
