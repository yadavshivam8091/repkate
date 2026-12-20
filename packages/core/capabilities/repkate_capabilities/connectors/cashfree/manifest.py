"""Cashfree Payment Gateway provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import CashfreeConnection

PROVIDER = ProviderManifest(
    name="cashfree",
    display_name="Cashfree Payments",
    category="connector",
    runner="native",
    connection=CashfreeConnection().to_spec(),
    protocols={"request_response", "webhook"},
    capability_modules=("capabilities",),
    base_url="https://api.cashfree.com/pg",
    allowed_hosts=("api.cashfree.com",),
)
