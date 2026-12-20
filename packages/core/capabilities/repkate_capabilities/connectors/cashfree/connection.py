"""Cashfree API-key connection declaration."""

from repkate_contracts import ApiKeyConnection, ConnectionField, HeaderAuth, TestRequest


class CashfreeConnection(ApiKeyConnection):
    fields: list[ConnectionField] = [
        ConnectionField(name="client_id", label="Client ID", secret=False),
        ConnectionField(name="client_secret", label="Client secret"),
    ]
    authenticate: HeaderAuth = HeaderAuth(
        header="x-client-id",
        template="{client_id}",
        additional_headers={
            "x-client-secret": "{client_secret}",
            "x-api-version": "2025-01-01",
        },
    )
    test: TestRequest = TestRequest(url="https://api.cashfree.com/pg/orders?limit=1")
