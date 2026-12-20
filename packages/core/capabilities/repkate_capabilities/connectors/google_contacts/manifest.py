"""Google Contacts provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import GoogleContactsConnection

PROVIDER = ProviderManifest(
    name="google_contacts",
    display_name="Google Contacts",
    category="connector",
    runner="native",
    connection=GoogleContactsConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    base_url="https://people.googleapis.com/v1",
    allowed_hosts=("people.googleapis.com",),
)
