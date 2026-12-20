"""Shiprocket email/password token-exchange connection declaration."""

from repkate_contracts import ConnectionField, TestRequest, TokenExchangeConnection


class ShiprocketConnection(TokenExchangeConnection):
    fields: list[ConnectionField] = [
        ConnectionField(name="email", label="API user email", secret=False),
        ConnectionField(name="password", label="API user password"),
    ]
    token_url: str = "https://apiv2.shiprocket.in/v1/external/auth/login"
    request_fields: dict[str, str] = {"email": "email", "password": "password"}
    access_token_field: str = "token"
    default_expires_in_seconds: int = 864_000
    test: TestRequest = TestRequest(
        url="https://apiv2.shiprocket.in/v1/external/orders?per_page=1"
    )
