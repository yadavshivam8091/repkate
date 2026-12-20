"""Connection strategies — one class per connection kind, all in one place.

Each class turns what a connector DECLARED (its ``spec.py`` contract) into
concrete URLs and ``PreparedRequest`` descriptions. Nothing here performs I/O:
the caller (the backend) executes the requests these return.

Two layers, deliberately:

* the **uniform surface** on ``ConnectionBase`` — ``authorize_url`` /
  ``complete`` / ``renew`` / ``finish_credentials`` / ``is_backend_managed`` /
  ``lifecycle_owner``. A caller resolves a connector with ``from_spec()`` and
  calls these SAME methods for every kind, never type-checking what it got.
  Defaults answer "not applicable", so a kind overrides only what it does.
* the **precise per-kind methods** underneath — ``token_request``,
  ``refresh_request``, ``parse_tokens``, ``validation_request`` — which keep
  their own exact signatures (OAuth2's takes a code + client credentials;
  TokenExchange's takes the credential map). The uniform methods are thin
  binders onto these; the mechanics are not flattened into one shape.
"""

from __future__ import annotations

import base64
from typing import Any, Literal, Self
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .spec import (
    Authenticate,
    BasicAuth,
    ConnectAttempt,
    ConnectionField,
    ConnectionKind,
    ConnectionOrigin,
    ConnectionSpec,
    HeaderAuth,
    OAuth2,
    PreparedRequest,
    QueryAuth,
    TestRequest,
    TokenExchange,
)

__all__ = [
    "ApiKeyConnection",
    "BasicAuthConnection",
    "ConnectionBase",
    "GuidedLoginConnection",
    "OAuth2Connection",
    "TokenExchangeConnection",
]


class ConnectionBase(BaseModel):
    """Base of generic connection strategies; it never performs HTTP."""

    model_config = ConfigDict(extra="forbid")

    origin: ConnectionOrigin | None = None

    def kind(self) -> ConnectionKind:
        raise NotImplementedError

    def validation_request(self, credentials: dict[str, str]) -> PreparedRequest | None:
        raise NotImplementedError

    def to_spec(self) -> ConnectionSpec:
        raise NotImplementedError

    # ── Uniform lifecycle surface ──────────────────────────────────────────
    # A caller resolves a connector to its strategy via from_spec() and calls
    # these SAME methods regardless of kind — never isinstance/kind()==. Each
    # kind's real, distinct mechanics (redirect->authorize->refresh for OAuth2,
    # one exchange call for TokenExchange, no exchange at all for
    # ApiKey/BasicAuth) live in that class's own override below; these are
    # just the generic entry points that call into them. Defaults here answer
    # "not applicable" for kinds that don't override.

    def redirect_url(self, attempt: ConnectAttempt) -> str | None:
        """URL to send the user to so they can authorize, or None when this kind
        has no redirect step. Named distinctly from OAuth2Connection's precise
        ``authorize_url(client_id, redirect_uri, state)`` — that stays the real
        mechanic; this is the uniform binder onto it."""
        return None

    def complete(self, attempt: ConnectAttempt) -> PreparedRequest | None:
        """Request that exchanges what the user provided for the credential to
        store, or None when there is nothing to exchange — ApiKey/BasicAuth's
        ``attempt.submitted`` fields ARE the credential already."""
        return None

    def renew(self, attempt: ConnectAttempt) -> PreparedRequest | None:
        """Request that refreshes ``attempt.held``, or None if unsupported.

        Named ``renew`` (not ``refresh``) because ``OAuth2Connection`` already
        has a ``refresh: bool`` FIELD — a method of the same name would shadow
        it (pydantic warns; the field wins, breaking this method entirely).
        """
        return None

    def finish_credentials(
        self, *, source: dict[str, str], parsed: dict[str, str]
    ) -> dict[str, str]:
        """Combine what was submitted/held before (``source``) with what
        complete()/renew()'s request returned (``parsed``) into the final
        credential to store. Default keeps just ``parsed``."""
        return parsed

    def is_backend_managed(self) -> bool:
        """True when the backend is the sole custodian (key2 alone; the runtime
        gets a scoped view, never the raw blob) rather than the credential also
        being key1-sealed for the runtime to open directly."""
        return False

    def lifecycle_owner(self) -> bool:
        """False when something else owns this kind's connect flow entirely — the
        guided-login browser machinery. The backend's lifecycle methods return
        "not applicable" for those instead of doing anything."""
        return True

    def validation_values(self, credentials: dict[str, str]) -> dict[str, str]:
        """Normalize a declared tenant origin before its connection test runs."""
        if self.origin is None:
            return credentials
        origin_value = self.origin.normalized_url(
            _required(credentials, self.origin.field)
        )
        return {
            **credentials,
            self.origin.field: origin_value,
        }

    @classmethod
    def from_spec(cls, spec: ConnectionSpec) -> ConnectionBase:
        """Recreate a generic parent strategy from catalog data only."""
        if spec.kind == "oauth2":
            assert spec.oauth is not None
            return OAuth2Connection(
                auth_url=spec.oauth.auth_url,
                token_url=spec.oauth.token_url,
                scopes=spec.oauth.scopes,
                pkce=spec.oauth.pkce,
                refresh=spec.oauth.refresh,
                extra_auth_params=spec.oauth.extra_auth_params,
                access_token_header=spec.oauth.access_token_header,
                access_token_template=spec.oauth.access_token_template,
                test=spec.test,
                origin=spec.origin,
            )
        if spec.kind == "api_key":
            assert spec.authenticate is not None
            return ApiKeyConnection(
                fields=spec.fields,
                authenticate=spec.authenticate,
                test=spec.test,
                origin=spec.origin,
            )
        if spec.kind == "basic":
            if not isinstance(spec.authenticate, BasicAuth):
                raise ValueError("basic connection requires basic authentication")
            return BasicAuthConnection(
                fields=spec.fields,
                username_field=spec.authenticate.username_field,
                password_field=spec.authenticate.password_field,
                test=spec.test,
                origin=spec.origin,
            )
        if spec.kind == "token_exchange":
            assert spec.token_exchange is not None
            return TokenExchangeConnection(
                fields=spec.fields,
                token_url=spec.token_exchange.token_url,
                request_fields=spec.token_exchange.request_fields,
                access_token_field=spec.token_exchange.access_token_field,
                access_token_header=spec.token_exchange.access_token_header,
                access_token_template=spec.token_exchange.access_token_template,
                expires_in_field=spec.token_exchange.expires_in_field,
                default_expires_in_seconds=spec.token_exchange.default_expires_in_seconds,
                test=spec.test,
                origin=spec.origin,
            )
        if spec.kind == "guided_login":
            return GuidedLoginConnection()
        raise ValueError(f"{spec.kind!r} is represented by a bare connection string")


class OAuth2Connection(ConnectionBase):
    auth_url: str = Field(min_length=1)
    token_url: str = Field(min_length=1)
    scopes: list[str] = Field(default_factory=list)
    pkce: bool = False
    refresh: bool = True
    extra_auth_params: dict[str, str] = Field(default_factory=dict)
    access_token_header: str = "Authorization"
    access_token_template: str = "Bearer {access_token}"
    test: TestRequest | None = None

    def kind(self) -> Literal["oauth2"]:
        return "oauth2"

    def authorize_url(self, client_id: str, redirect_uri: str, state: str) -> str:
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            **self.extra_auth_params,
        }
        if self.scopes:
            params["scope"] = " ".join(self.scopes)
        return _url_with_params(self.auth_url, params)

    def token_request(
        self, code: str, client_id: str, client_secret: str, redirect_uri: str
    ) -> PreparedRequest:
        return PreparedRequest(
            method="POST",
            url=self.token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            form_body={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
            },
        )

    def refresh_request(
        self, refresh_token: str, client_id: str, client_secret: str
    ) -> PreparedRequest:
        if not self.refresh:
            raise ValueError("this OAuth2 connection does not support refresh tokens")
        return PreparedRequest(
            method="POST",
            url=self.token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            form_body={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
            },
        )

    def parse_tokens(self, response_json: dict[str, Any]) -> dict[str, str]:
        access_token = response_json.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise ValueError("OAuth token response has no access_token")
        tokens = {"access_token": access_token}
        for key in ("refresh_token", "token_type", "scope"):
            value = response_json.get(key)
            if isinstance(value, str):
                tokens[key] = value
        expires_in = response_json.get("expires_in")
        if isinstance(expires_in, int | float):
            tokens["expires_in"] = str(expires_in)
        return tokens

    def validation_request(self, tokens: dict[str, str]) -> PreparedRequest | None:
        if self.test is None:
            return None
        token = tokens.get("access_token") or tokens.get("token")
        if not token:
            raise ValueError("OAuth validation requires access_token")
        values = self.validation_values(tokens)
        return _prepared(
            self.test,
            values=values,
            headers={
                self.access_token_header: _format_template(self.access_token_template, values)
            },
        )

    def to_spec(self) -> ConnectionSpec:
        return ConnectionSpec(
            kind=self.kind(),
            oauth=OAuth2(
                auth_url=self.auth_url,
                token_url=self.token_url,
                scopes=self.scopes,
                pkce=self.pkce,
                refresh=self.refresh,
                extra_auth_params=self.extra_auth_params,
                access_token_header=self.access_token_header,
                access_token_template=self.access_token_template,
            ),
            test=self.test,
            origin=self.origin,
        )

    # ── Uniform lifecycle surface (see ConnectionBase) ──

    def redirect_url(self, attempt: ConnectAttempt) -> str | None:
        if not (attempt.client_id and attempt.redirect_uri and attempt.state):
            raise ValueError("OAuth2 redirect requires client_id, redirect_uri and state")
        return self.authorize_url(attempt.client_id, attempt.redirect_uri, attempt.state)

    def complete(self, attempt: ConnectAttempt) -> PreparedRequest | None:
        if not (
            attempt.code
            and attempt.client_id
            and attempt.client_secret
            and attempt.redirect_uri
        ):
            raise ValueError(
                "OAuth2 completion requires code, client credentials and redirect_uri"
            )
        return self.token_request(
            attempt.code, attempt.client_id, attempt.client_secret, attempt.redirect_uri
        )

    def renew(self, attempt: ConnectAttempt) -> PreparedRequest | None:
        if not self.refresh:  # the bool FIELD, not this method
            return None
        refresh_token = attempt.held.get("refresh_token")
        if not refresh_token or not attempt.client_id or not attempt.client_secret:
            return None
        return self.refresh_request(
            refresh_token, attempt.client_id, attempt.client_secret
        )

    def finish_credentials(
        self, *, source: dict[str, str], parsed: dict[str, str]
    ) -> dict[str, str]:
        # Carry the prior refresh_token over only if the server didn't return a
        # new one — and only when there IS a prior one (refresh; on complete(),
        # `source` is empty, so this is a no-op).
        if source.get("refresh_token"):
            parsed.setdefault("refresh_token", source["refresh_token"])
        return parsed

    def is_backend_managed(self) -> bool:
        return True


class ApiKeyConnection(ConnectionBase):
    fields: list[ConnectionField] = Field(min_length=1)
    authenticate: HeaderAuth | QueryAuth | BasicAuth
    test: TestRequest | None = None

    @model_validator(mode="after")
    def _references_declared_fields(self) -> Self:
        names = {field.name for field in self.fields}
        if isinstance(self.authenticate, BasicAuth):
            required = {self.authenticate.username_field, self.authenticate.password_field}
            if not required <= names:
                raise ValueError("authentication references an undeclared field")
        return self

    def kind(self) -> Literal["api_key"]:
        return "api_key"

    def validate_request(self, values: dict[str, str]) -> PreparedRequest | None:
        if self.test is None:
            return None
        return _authenticated_request(self.test, self.authenticate, values)

    def validation_request(self, credentials: dict[str, str]) -> PreparedRequest | None:
        return self.validate_request(self.validation_values(credentials))

    def to_spec(self) -> ConnectionSpec:
        return ConnectionSpec(
            kind=self.kind(),
            fields=self.fields,
            authenticate=self.authenticate,
            test=self.test,
            origin=self.origin,
        )


class BasicAuthConnection(ConnectionBase):
    fields: list[ConnectionField] = Field(min_length=1)
    username_field: str = Field(min_length=1)
    password_field: str = Field(min_length=1)
    test: TestRequest | None = None

    @model_validator(mode="after")
    def _references_declared_fields(self) -> Self:
        names = {field.name for field in self.fields}
        if self.username_field not in names or self.password_field not in names:
            raise ValueError("basic authentication references an undeclared field")
        return self

    def kind(self) -> Literal["basic"]:
        return "basic"

    def validate_request(self, values: dict[str, str]) -> PreparedRequest | None:
        if self.test is None:
            return None
        return _authenticated_request(
            self.test,
            BasicAuth(username_field=self.username_field, password_field=self.password_field),
            values,
        )

    def validation_request(self, credentials: dict[str, str]) -> PreparedRequest | None:
        return self.validate_request(self.validation_values(credentials))

    def to_spec(self) -> ConnectionSpec:
        return ConnectionSpec(
            kind=self.kind(),
            fields=self.fields,
            authenticate=BasicAuth(
                username_field=self.username_field, password_field=self.password_field
            ),
            test=self.test,
            origin=self.origin,
        )


class TokenExchangeConnection(ConnectionBase):
    """Declarative credential-to-token exchange for non-OAuth providers."""

    fields: list[ConnectionField] = Field(min_length=1)
    token_url: str = Field(min_length=1)
    request_fields: dict[str, str] = Field(min_length=1)
    access_token_field: str = Field(default="access_token", min_length=1)
    access_token_header: str = "Authorization"
    access_token_template: str = "Bearer {access_token}"
    expires_in_field: str | None = None
    default_expires_in_seconds: int | None = Field(default=None, gt=0)
    test: TestRequest | None = None

    @model_validator(mode="after")
    def _references_declared_fields(self) -> Self:
        declared = {field.name for field in self.fields}
        unknown = set(self.request_fields.values()) - declared
        if unknown:
            raise ValueError(
                f"token exchange references undeclared fields: {', '.join(sorted(unknown))}"
            )
        return self

    def kind(self) -> Literal["token_exchange"]:
        return "token_exchange"

    def token_request(self, credentials: dict[str, str]) -> PreparedRequest:
        return PreparedRequest(
            method="POST",
            url=self.token_url,
            headers={"Content-Type": "application/json"},
            json_body={
                request_field: _required(credentials, credential_field)
                for request_field, credential_field in self.request_fields.items()
            },
        )

    def parse_tokens(self, response_json: dict[str, Any]) -> dict[str, str]:
        token = response_json.get(self.access_token_field)
        if not isinstance(token, str) or not token:
            raise ValueError(
                f"token exchange response has no {self.access_token_field!r} string"
            )
        result = {"access_token": token}
        if self.expires_in_field is not None:
            expires_in = response_json.get(self.expires_in_field)
            if isinstance(expires_in, int | float):
                result["expires_in"] = str(expires_in)
        elif self.default_expires_in_seconds is not None:
            result["expires_in"] = str(self.default_expires_in_seconds)
        return result

    def validation_request(self, credentials: dict[str, str]) -> PreparedRequest | None:
        if self.test is None:
            return None
        values = self.validation_values(credentials)
        token = _required(values, "access_token")
        return _prepared(
            self.test,
            values=values,
            headers={
                self.access_token_header: _format_template(
                    self.access_token_template, {**values, "access_token": token}
                )
            },
        )

    def to_spec(self) -> ConnectionSpec:
        return ConnectionSpec(
            kind=self.kind(),
            fields=self.fields,
            token_exchange=TokenExchange(
                token_url=self.token_url,
                request_fields=self.request_fields,
                access_token_field=self.access_token_field,
                access_token_header=self.access_token_header,
                access_token_template=self.access_token_template,
                expires_in_field=self.expires_in_field,
                default_expires_in_seconds=self.default_expires_in_seconds,
            ),
            test=self.test,
            origin=self.origin,
        )

    # ── Uniform lifecycle surface (see ConnectionBase) ──

    def complete(self, attempt: ConnectAttempt) -> PreparedRequest | None:
        return self.token_request(attempt.submitted)

    def renew(self, attempt: ConnectAttempt) -> PreparedRequest | None:
        # No separate refresh endpoint — re-running the same exchange with the
        # held credentials IS the renewal.
        return self.token_request(attempt.held)

    def finish_credentials(
        self, *, source: dict[str, str], parsed: dict[str, str]
    ) -> dict[str, str]:
        # The source credentials stay: they are what mints the next token.
        return {**source, **parsed}

    def is_backend_managed(self) -> bool:
        return True


class GuidedLoginConnection(ConnectionBase):
    """Marker strategy: browser machinery owns its guided-login flow."""

    def kind(self) -> Literal["guided_login"]:
        return "guided_login"

    def validation_request(self, credentials: dict[str, str]) -> None:
        _ = credentials
        return None

    def to_spec(self) -> ConnectionSpec:
        return ConnectionSpec(kind=self.kind())

    def lifecycle_owner(self) -> bool:
        # The runtime browser flow owns this end to end; the backend's connect
        # lifecycle answers "not applicable" rather than acting. Flip to True
        # (and implement the uniform methods) when guided login is enabled here.
        return False


def _prepared(
    test: TestRequest,
    *,
    values: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> PreparedRequest:
    return PreparedRequest(
        method=test.method,
        url=_test_url(test, values or {}),
        headers={**test.headers, **(headers or {})},
        json_body=test.json_body,
        expect_status=test.expect_status,
    )


def _authenticated_request(
    test: TestRequest, authenticate: Authenticate, values: dict[str, str]
) -> PreparedRequest:
    request = _prepared(test, values=values)
    if isinstance(authenticate, HeaderAuth):
        request.headers[authenticate.header] = _format_template(authenticate.template, values)
        request.headers.update(
            {
                header: _format_template(template, values)
                for header, template in authenticate.additional_headers.items()
            }
        )
    elif isinstance(authenticate, QueryAuth):
        request.params[authenticate.param] = _format_template(authenticate.template, values)
    else:
        username = _required(values, authenticate.username_field)
        password = _required(values, authenticate.password_field)
        encoded = base64.b64encode(f"{username}:{password}".encode()).decode()
        request.headers["Authorization"] = f"Basic {encoded}"
    return request


def _format_template(template: str, values: dict[str, str]) -> str:
    try:
        return template.format_map(_RequiredValues(values))
    except ValueError as exc:
        raise ValueError(f"invalid authentication template {template!r}") from exc


def _required(values: dict[str, str], field: str) -> str:
    value = values.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(f"credential value {field!r} is required")
    return value


def _test_url(test: TestRequest, values: dict[str, str]) -> str:
    url = test.url
    for placeholder, credential_field in test.credential_url_fields.items():
        value = _required(values, credential_field)
        # Origins are values such as ``https://merchant.example``; preserving
        # the URL delimiters is required before the transport validates it.
        url = url.replace(f"{{{placeholder}}}", quote(value, safe=".:/"))
    return url


class _RequiredValues(dict[str, str]):
    def __missing__(self, key: str) -> str:
        raise ValueError(f"credential value {key!r} is required")


def _url_with_params(url: str, params: dict[str, str]) -> str:
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update(params)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))