"""WooCommerce API-key connection declaration."""

from repkate_contracts import BasicAuthConnection, ConnectionField, ConnectionOrigin, TestRequest


class WooCommerceConnection(BasicAuthConnection):
    fields: list[ConnectionField] = [
        ConnectionField(name="store_url", label="Store URL", secret=False),
        ConnectionField(name="consumer_key", label="Consumer key"),
        ConnectionField(name="consumer_secret", label="Consumer secret"),
    ]
    username_field: str = "consumer_key"
    password_field: str = "consumer_secret"
    origin: ConnectionOrigin = ConnectionOrigin(field="store_url", allow_public_hosts=True)
    test: TestRequest = TestRequest(
        url="{store_url}/wp-json/wc/v3/system_status",
        credential_url_fields={"store_url": "store_url"},
    )
