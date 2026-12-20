"""Declarative connection contracts — data only, no behavior. What a connector DECLARES about how it is connected: its fields, its OAuth or"""


from __future__ import annotations

import ipaddress
import re
from typing import Any, Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

ConnectionKind = Literal[
    "oauth2",
    "api_key",
    "basic",
    "token_exchange",
    "guided_login",
    "platform",
    "none",
]
_URL_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


class ConnectionField(BaseModel):
    """One user-entered credential field (drives the connect form)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    label: str = ""
    secret: bool = True
    required: bool = True


class ConnectionOrigin(BaseModel):
    """A connection-owned HTTPS origin used by a provider with tenant-specific URLs.

    The origin remains in the connection credential envelope so a capability can
    never select an arbitrary host. ``allowed_host_suffixes`` is used where a
    provider owns every tenant hostname (for example ``*.myshopify.com``).
    ``allow_public_hosts`` is reserved for self-hosted products such as
    WooCommerce; the backend validates its supplied HTTPS URL at connect time.
    """

    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1)
    allowed_host_suffixes: tuple[str, ...] = ()
    allow_public_hosts: bool = False

    @model_validator(mode="after")
    def _policy_is_explicit(self) -> Self:
        if not self.allowed_host_suffixes and not self.allow_public_hosts:
            raise ValueError(
                "connection origin requires allowed_host_suffixes or allow_public_hosts"
            )
        for suffix in self.allowed_host_suffixes:
            normalized = suffix.lower().rstrip(".")
            if not normalized or "." not in normalized or "://" in normalized:
                raise ValueError("connection origin host suffixes must be DNS suffixes")
        return self

    def normalized_url(self, value: str) -> str:
        """Validate one stored tenant origin and return its canonical HTTPS URL."""
        candidate = value.strip()
        if not candidate:
            raise ValueError(f"credential value {self.field!r} is required")
        candidate = candidate if "://" in candidate else f"https://{candidate}"
        parsed = urlsplit(candidate)
        host = (parsed.hostname or "").lower().rstrip(".")
        if (
            parsed.scheme != "https"
            or not host
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in {"", "/"}
            or parsed.port not in {None, 443}
        ):
            raise ValueError("connection origin must be a bare HTTPS hostname")
        if host in {"localhost", "localdomain"} or host.endswith(
            (".localhost", ".local", ".internal")
        ):
            raise ValueError("connection origin cannot target a local hostname")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError("connection origin must use a public DNS hostname")
        suffixes = tuple(item.lower().rstrip(".") for item in self.allowed_host_suffixes)
        if suffixes and not any(host.endswith(f".{suffix}") for suffix in suffixes):
            raise ValueError("connection origin is outside the provider host policy")
        if not suffixes and (not self.allow_public_hosts or "." not in host):
            raise ValueError("connection origin is not an approved public hostname")
        return f"https://{host}"


class OAuth2(BaseModel):
    """The endpoints and options of an OAuth authorization-code flow."""

    model_config = ConfigDict(extra="forbid")

    auth_url: str = Field(min_length=1)
    token_url: str = Field(min_length=1)
    scopes: list[str] = Field(default_factory=list)
    pkce: bool = False
    refresh: bool = True
    extra_auth_params: dict[str, str] = Field(default_factory=dict)
    access_token_header: str = "Authorization"
    access_token_template: str = "Bearer {access_token}"


class TokenExchange(BaseModel):
    """Credential exchange performed by the generic connection engine.

    This covers providers such as Shiprocket that issue a bearer token from
    connector-owned credentials but do not expose a normal OAuth flow.
    """

    model_config = ConfigDict(extra="forbid")

    token_url: str = Field(min_length=1)
    request_fields: dict[str, str] = Field(min_length=1)
    access_token_field: str = Field(default="access_token", min_length=1)
    access_token_header: str = "Authorization"
    access_token_template: str = "Bearer {access_token}"
    expires_in_field: str | None = None
    default_expires_in_seconds: int | None = Field(default=None, gt=0)


class HeaderAuth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["header"] = "header"
    header: str = "Authorization"
    template: str = "Bearer {token}"
    additional_headers: dict[str, str] = Field(default_factory=dict)


class BearerAuth(BaseModel):
    """`Authorization: Bearer <field>` — what the published catalog actually says.

    Semantically a `HeaderAuth` whose token comes from a NAMED credential field,
    which is the one thing header form cannot express. It exists because 5,831 of
    the catalog's connector documents declare `kind: "bearer"` and none declare
    `header`: rejecting it made three quarters of the catalog ineligible, and
    every workflow step referencing those connectors read as "not in the
    catalog" — a missing union member reported as missing data.
    """

    model_config = ConfigDict(extra="forbid")

    kind: Literal["bearer"] = "bearer"
    #: Which credential field holds the token.
    field: str = "access_token"
    header: str = "Authorization"
    template: str = "Bearer {token}"
    additional_headers: dict[str, str] = Field(default_factory=dict)


class BasicAuth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["basic"] = "basic"
    username_field: str
    password_field: str


class QueryAuth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["query"] = "query"
    param: str
    template: str = "{token}"


Authenticate = HeaderAuth | BearerAuth | BasicAuth | QueryAuth


class TestRequest(BaseModel):
    """A side-effect-free request used to prove a connection works."""

    model_config = ConfigDict(extra="forbid")

    method: Literal["GET", "POST"] = "GET"
    url: str = Field(min_length=1)
    credential_url_fields: dict[str, str] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    json_body: Any = None
    expect_status: int = 200

    @model_validator(mode="after")
    def _credential_url_fields_match(self) -> Self:
        placeholders = set(_URL_PLACEHOLDER_RE.findall(self.url))
        if placeholders != set(self.credential_url_fields):
            raise ValueError(
                "test request URL placeholders must exactly match credential_url_fields"
            )
        return self


class PreparedRequest(BaseModel):
    """A request description for an I/O owner to execute."""

    model_config = ConfigDict(extra="forbid")

    method: Literal["GET", "POST"]
    url: str
    headers: dict[str, str] = Field(default_factory=dict)
    params: dict[str, str] = Field(default_factory=dict)
    json_body: Any = None
    form_body: dict[str, str] | None = None
    expect_status: int = 200

    @model_validator(mode="after")
    def _has_one_body_encoding(self) -> Self:
        if self.json_body is not None and self.form_body is not None:
            raise ValueError("prepared request cannot contain both json_body and form_body")
        return self


class ConnectionSpec(BaseModel):
    """The serializable connect-time contract exported in the catalog."""

    model_config = ConfigDict(extra="forbid")

    kind: ConnectionKind
    fields: list[ConnectionField] = Field(default_factory=list)
    oauth: OAuth2 | None = None
    token_exchange: TokenExchange | None = None
    origin: ConnectionOrigin | None = None
    authenticate: Authenticate | None = Field(default=None, discriminator="kind")
    test: TestRequest | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.kind == "oauth2":
            if self.oauth is None:
                raise ValueError("oauth2 connection requires the oauth endpoints block")
        elif self.oauth is not None:
            raise ValueError(f"{self.kind} connection must not carry an oauth block")
        if self.kind == "token_exchange":
            if self.token_exchange is None:
                raise ValueError("token_exchange connection requires the token_exchange block")
            if not self.fields:
                raise ValueError("token_exchange connection must declare its fields")
            if self.authenticate is not None:
                raise ValueError("token_exchange authentication is declared in token_exchange")
        elif self.token_exchange is not None:
            raise ValueError(f"{self.kind} connection must not carry a token_exchange block")
        if self.kind in {"api_key", "basic"}:
            if not self.fields:
                raise ValueError(f"{self.kind} connection must declare its fields")
            # ``authenticate`` is OPTIONAL: it says how to SIGN a provider request,
            # which only matters when this process makes the call. A spec derived
            # from an Activepieces piece cannot supply it — the piece authenticates
            # internally and never exposes the header/template — and the backend no
            # longer needs it, since execution and connection testing both happen in
            # the connector service. What a spec MUST carry is ``fields``: what to
            # collect from the user. Asking for an executable strategy from such a
            # spec still fails loudly, in ``ConnectionBase.from_spec``.
        if self.kind in {"guided_login", "platform", "none"} and (
            self.fields or self.authenticate or self.test or self.origin
        ):
            raise ValueError(f"{self.kind} connection carries no fields/authenticate/test")
        declared = {field.name for field in self.fields}
        if self.origin is not None and self.origin.field not in declared:
            raise ValueError(f"connection origin references undeclared field {self.origin.field!r}")
        if self.token_exchange is not None:
            unknown = set(self.token_exchange.request_fields.values()) - declared
            if unknown:
                raise ValueError(
                    f"token_exchange references undeclared fields: {', '.join(sorted(unknown))}"
                )
        if isinstance(self.authenticate, BasicAuth):
            for name in (self.authenticate.username_field, self.authenticate.password_field):
                if name not in declared:
                    raise ValueError(f"basic auth references undeclared field {name!r}")
        return self

    def connection_type(self) -> str:
        return {
            "oauth2": "oauth",
            "api_key": "credential",
            "basic": "credential",
            "token_exchange": "credential",
            "guided_login": "guided_login",
            "platform": "platform",
            "none": "none",
        }[self.kind]


class ConnectAttempt(BaseModel):
    """Everything available when completing or renewing a connection.

    One parameter object, rather than each generic method taking the union of
    every kind's params as optionals: a kind reads only the fields it needs
    (OAuth2 → ``code`` + client credentials + ``redirect_uri``; TokenExchange →
    ``submitted``/``held``; ApiKey/BasicAuth → nothing, their submitted fields
    ARE the credential). A future input is one field here, not a signature
    change across five classes — and no kind is handed params it ignores.
    """

    model_config = ConfigDict(extra="forbid")

    #: Connect-form fields the user filled (empty for a pure OAuth redirect).
    submitted: dict[str, str] = Field(default_factory=dict)
    #: Already-stored credentials, on a renew (empty when first completing).
    held: dict[str, str] = Field(default_factory=dict)
    #: OAuth authorization code returned to the redirect URI.
    code: str | None = None
    #: The platform's registered app credentials for this provider.
    client_id: str | None = None
    client_secret: str | None = None
    #: Where the provider sent (or will send) the user back.
    redirect_uri: str | None = None
    #: CSRF token for the redirect round trip. Generated, persisted and verified
    #: by the I/O owner (the backend — it needs a store and a TTL); carried here
    #: only so a kind can embed it in the authorize URL it builds.
    state: str | None = None
