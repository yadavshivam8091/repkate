"""Microsoft Excel 365 provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import MicrosoftExcelConnection

PROVIDER = ProviderManifest(
    name="microsoft_excel",
    display_name="Microsoft Excel 365",
    category="connector",
    runner="native",
    connection=MicrosoftExcelConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/microsoftexcel.svg",
    base_url="https://graph.microsoft.com/v1.0",
    allowed_hosts=("graph.microsoft.com",),
)
