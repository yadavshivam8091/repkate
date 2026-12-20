"""Google Sheets provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import GoogleSheetsConnection

PROVIDER = ProviderManifest(
    name="google_sheets",
    display_name="Google Sheets",
    category="connector",
    runner="native",
    connection=GoogleSheetsConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/googlesheets.svg",
    base_url="https://sheets.googleapis.com/v4",
    allowed_hosts=("sheets.googleapis.com",),
)
