"""Razorpay provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import RazorpayConnection

PROVIDER = ProviderManifest(
    name="razorpay",
    display_name="Razorpay",
    category="connector",
    runner="native",
    connection=RazorpayConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/razorpay.svg",
    base_url="https://api.razorpay.com",
    allowed_hosts=("api.razorpay.com",),
)
