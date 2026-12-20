"""WhatsApp Cloud API connection declaration."""

from repkate_contracts import ApiKeyConnection, ConnectionField, HeaderAuth, TestRequest


class WhatsAppConnection(ApiKeyConnection):
    fields: list[ConnectionField] = [
        ConnectionField(name="access_token", label="Access token"),
        ConnectionField(
            name="phone_number_id",
            label="Phone number ID",
            secret=False,
        ),
    ]
    authenticate: HeaderAuth = HeaderAuth(template="Bearer {access_token}")
    test: TestRequest = TestRequest(url="https://graph.facebook.com/v23.0/me")
