"""WhatsApp Business provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import WhatsAppConnection

PROVIDER = ProviderManifest(
    name="whatsapp",
    display_name="WhatsApp Business",
    category="connector",
    runner="native",
    connection=WhatsAppConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/whatsapp.svg",
    base_url="https://graph.facebook.com/v23.0",
    allowed_hosts=("graph.facebook.com",),
)
