"""ConnectionSpec: kind-consistency rules + the legacy type mapping."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from repkate_backend.modules.integration_service.connection import (
    ApiKeyConnection,
    BasicAuth,
    BasicAuthConnection,
    ConnectionBase,
    ConnectionField,
    ConnectionOrigin,
    ConnectionSpec,
    GuidedLoginConnection,
    HeaderAuth,
    OAuth2,
    OAuth2Connection,
    QueryAuth,
    TokenExchangeConnection,
)
from repkate_backend.modules.integration_service.connection import (
    TestRequest as ConnTestRequest,
)


def _oauth_spec() -> ConnectionSpec:
    return ConnectionSpec(
        kind="oauth2",
        oauth=OAuth2(
            auth_url="https://app.hubspot.com/oauth/authorize",
            token_url="https://api.hubapi.com/oauth/v1/token",
            scopes=["crm.objects.contacts.read"],
        ),
        test=ConnTestRequest(
            url="https://api.hubapi.com/oauth/v1/access-tokens", expect_status=200
        ),
    )


def _api_key_spec() -> ConnectionSpec:
    return ConnectionSpec(
        kind="api_key",
        fields=[ConnectionField(name="bot_token", label="Bot token")],
        authenticate=HeaderAuth(template="Bearer {bot_token}"),
        test=ConnTestRequest(url="https://slack.com/api/auth.test"),
    )


def test_oauth2_and_api_key_specs_validate() -> None:
    assert _oauth_spec().connection_type() == "oauth"
    assert _api_key_spec().connection_type() == "credential"


def test_basic_auth_fields_must_be_declared() -> None:
    spec = ConnectionSpec(
        kind="basic",
        fields=[ConnectionField(name="key_id"), ConnectionField(name="key_secret")],
        authenticate=BasicAuth(username_field="key_id", password_field="key_secret"),
        test=ConnTestRequest(url="https://api.razorpay.com/v1/payments?count=1"),
    )
    assert spec.connection_type() == "credential"
    with pytest.raises(ValidationError, match="undeclared field"):
        ConnectionSpec(
            kind="basic",
            fields=[ConnectionField(name="key_id")],
            authenticate=BasicAuth(username_field="key_id", password_field="missing"),
        )


@pytest.mark.parametrize(
    "bad,match",
    [
        ({"kind": "oauth2"}, "requires the oauth endpoints"),
        ({"kind": "api_key", "authenticate": {"kind": "header"}}, "must declare its fields"),
        (
            {
                "kind": "none",
                "test": {"url": "https://x.test/me"},
            },
            "carries no fields/authenticate/test",
        ),
        (
            {
                "kind": "api_key",
                "fields": [{"name": "k"}],
                "authenticate": {"kind": "header"},
                "oauth": {"auth_url": "a", "token_url": "b"},
            },
            "must not carry an oauth block",
        ),
    ],
)
def test_inconsistent_specs_fail_loud(bad: dict[str, object], match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        ConnectionSpec.model_validate(bad)


def test_collect_only_api_key_spec_connects_without_signing() -> None:
    """A spec derived from an Activepieces piece declares WHAT to collect but not
    how to sign a request — the connector service does that. It must still become
    a strategy, or /config and the whole connect flow 400 for the AP-derived
    majority of the catalog. What it must NOT do is invent a local probe.
    """
    spec = ConnectionSpec.model_validate(
        {"kind": "api_key", "fields": [{"name": "bot_token", "label": "Bot Token"}]}
    )
    assert spec.connection_type() == "credential"
    assert spec.authenticate is None

    connection = ConnectionBase.from_spec(spec)

    assert connection.kind() == "api_key"
    assert connection.lifecycle_owner() is True
    # No authenticate and no test: nothing local can probe it, so validation is
    # the connector service's job.
    assert connection.validation_request({"bot_token": "xoxb-1"}) is None


def test_guided_login_and_platform_stay_bare() -> None:
    for kind, expected in [("guided_login", "guided_login"), ("platform", "platform")]:
        assert ConnectionSpec(kind=kind).connection_type() == expected  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("connection", "expected_type"),
    [
        (
            OAuth2Connection(
                auth_url="https://accounts.example.test/authorize",
                token_url="https://accounts.example.test/token",
                scopes=["messages.read"],
                test=ConnTestRequest(url="https://api.example.test/me"),
            ),
            OAuth2Connection,
        ),
        (
            ApiKeyConnection(
                fields=[ConnectionField(name="token")],
                authenticate=QueryAuth(param="api_key"),
                test=ConnTestRequest(url="https://api.example.test/me"),
            ),
            ApiKeyConnection,
        ),
        (
            BasicAuthConnection(
                fields=[ConnectionField(name="username"), ConnectionField(name="password")],
                username_field="username",
                password_field="password",
                test=ConnTestRequest(url="https://api.example.test/me"),
            ),
            BasicAuthConnection,
        ),
        (GuidedLoginConnection(), GuidedLoginConnection),
    ],
)
def test_connection_strategy_round_trips_to_generic_parent(
    connection: ConnectionBase, expected_type: type[ConnectionBase]
) -> None:
    reconstructed = ConnectionBase.from_spec(connection.to_spec())
    assert type(reconstructed) is expected_type
    assert reconstructed.to_spec() == connection.to_spec()


def test_generic_strategies_only_build_requests() -> None:
    api_key = ApiKeyConnection(
        fields=[ConnectionField(name="token")],
        authenticate=HeaderAuth(template="Token {token}"),
        test=ConnTestRequest(url="https://api.example.test/me"),
    )
    assert api_key.validate_request({"token": "secret"}).model_dump() == {
        "method": "GET",
        "url": "https://api.example.test/me",
        "headers": {"Authorization": "Token secret"},
        "params": {},
        "json_body": None,
        "form_body": None,
        "expect_status": 200,
    }


def test_oauth_token_requests_use_a_form_body_not_url_parameters() -> None:
    connection = OAuth2Connection(
        auth_url="https://accounts.example.test/authorize",
        token_url="https://accounts.example.test/token",
    )
    request = connection.token_request("code", "client", "secret", "https://app.test/callback")
    assert request.params == {}
    assert request.form_body == {
        "grant_type": "authorization_code",
        "code": "code",
        "client_id": "client",
        "client_secret": "secret",
        "redirect_uri": "https://app.test/callback",
    }


def test_token_exchange_and_dynamic_origin_round_trip() -> None:
    connection = TokenExchangeConnection(
        fields=[ConnectionField(name="email"), ConnectionField(name="password")],
        token_url="https://api.example.test/login",
        request_fields={"email": "email", "password": "password"},
        access_token_field="token",
        origin=ConnectionOrigin(field="store_url", allow_public_hosts=True),
    )
    # An origin must be an actual declared field, even when the token exchange
    # itself does not use it.
    with pytest.raises(ValidationError, match="origin references undeclared"):
        connection.to_spec()

    connection = TokenExchangeConnection(
        fields=[
            ConnectionField(name="email"),
            ConnectionField(name="password"),
            ConnectionField(name="store_url", secret=False),
        ],
        token_url="https://api.example.test/login",
        request_fields={"email": "email", "password": "password"},
        access_token_field="token",
        origin=ConnectionOrigin(field="store_url", allow_public_hosts=True),
    )
    request = connection.token_request({"email": "a@example.test", "password": "secret"})
    assert request.json_body == {"email": "a@example.test", "password": "secret"}
    assert ConnectionBase.from_spec(connection.to_spec()).to_spec() == connection.to_spec()


def test_connection_origin_normalizes_url_for_connection_validation() -> None:
    connection = BasicAuthConnection(
        fields=[
            ConnectionField(name="store_url", secret=False),
            ConnectionField(name="key"),
            ConnectionField(name="secret"),
        ],
        username_field="key",
        password_field="secret",
        origin=ConnectionOrigin(field="store_url", allow_public_hosts=True),
        test=ConnTestRequest(
            url="{store_url}/wp-json/wc/v3/system_status",
            credential_url_fields={"store_url": "store_url"},
        ),
    )
    request = connection.validation_request(
        {"store_url": "merchant.example.com", "key": "ck", "secret": "cs"}
    )
    assert request is not None
    assert request.url == "https://merchant.example.com/wp-json/wc/v3/system_status"
