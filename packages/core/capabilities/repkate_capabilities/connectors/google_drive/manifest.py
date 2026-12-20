"""Google Drive provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import GoogleDriveConnection

PROVIDER = ProviderManifest(
    name="google_drive",
    display_name="Google Drive",
    category="connector",
    runner="native",
    connection=GoogleDriveConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/googledrive.svg",
    base_url="https://www.googleapis.com/drive/v3",
    allowed_hosts=("www.googleapis.com",),
)
