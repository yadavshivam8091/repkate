"""Google Docs provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import GoogleDocsConnection

PROVIDER = ProviderManifest(
    name="google_docs",
    display_name="Google Docs",
    category="connector",
    runner="native",
    connection=GoogleDocsConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/googledocs.svg",
    base_url="https://docs.googleapis.com/v1",
    allowed_hosts=("docs.googleapis.com",),
)
