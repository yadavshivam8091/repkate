"""Razorpay connection declaration."""

from repkate_contracts import BasicAuthConnection, ConnectionField, TestRequest


class RazorpayConnection(BasicAuthConnection):
    fields: list[ConnectionField] = [
        ConnectionField(name="key_id", label="Key ID", secret=False),
        ConnectionField(name="key_secret", label="Key secret"),
    ]
    username_field: str = "key_id"
    password_field: str = "key_secret"
    test: TestRequest = TestRequest(url="https://api.razorpay.com/v1/payments?count=1")
