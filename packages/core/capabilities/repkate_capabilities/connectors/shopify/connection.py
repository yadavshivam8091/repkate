"""Shopify custom-app connection declaration."""

from repkate_contracts import (
    ApiKeyConnection,
    ConnectionField,
    ConnectionOrigin,
    HeaderAuth,
    TestRequest,
)


class ShopifyConnection(ApiKeyConnection):
    fields: list[ConnectionField] = [
        ConnectionField(name="shop_domain", label="Shop domain or URL", secret=False),
        ConnectionField(name="access_token", label="Admin API access token"),
    ]
    origin: ConnectionOrigin = ConnectionOrigin(
        field="shop_domain", allowed_host_suffixes=("myshopify.com",)
    )
    authenticate: HeaderAuth = HeaderAuth(
        header="X-Shopify-Access-Token", template="{access_token}"
    )
    test: TestRequest = TestRequest(
        url="{shop_domain}/admin/api/2026-07/shop.json",
        credential_url_fields={"shop_domain": "shop_domain"},
    )
