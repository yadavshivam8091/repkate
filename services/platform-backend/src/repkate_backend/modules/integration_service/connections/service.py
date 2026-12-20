"""Thin I/O shell around the ``connection`` strategies. Every connection kind answers the SAME uniform surface"""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol, cast

import httpx

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.integration_service.connection import (
    ConnectAttempt,
    ConnectionBase,
    ConnectionSpec,
    PreparedRequest,
)
from repkate_backend.modules.integration_service.vault import (
    CredentialCreate,
    CredentialType,
)

from .schema import (
    BeginConnectionOut,
    ConnectionConfigOut,
    ConnectionStatusOut,
    ConnectionUsageOut,
    RuntimeConnectionStatusOut,
    WorkflowUsageOut,
)
from .tester import ConnectionTesterPort

log = get_logger(__name__)

_STATE_TTL = timedelta(minutes=10)
_TOKEN_REFRESH_SKEW = timedelta(minutes=2)
_MAX_RESPONSE_BYTES = 1_048_576


# ── Exceptions ────────────────────────────────────────────────────────────


class ConnectionEngineError(Exception):
    status_code = 400


class ConnectorNotFoundError(ConnectionEngineError):
    status_code = 404


class InvalidConnectionRequest(ConnectionEngineError):
    status_code = 400


class InvalidConnectionState(ConnectionEngineError):
    status_code = 400


class ConnectionValidationError(ConnectionEngineError):
    status_code = 422


class ConnectionNotFoundError(ConnectionEngineError):
    status_code = 404


# ── Ports ─────────────────────────────────────────────────────────────────


class CatalogLookupPort(Protocol):
    async def __call__(self, connector: str) -> tuple[str, dict[str, Any] | None]: ...


class ConnectionRepositoryPort(Protocol):
    async def save_state(
        self, account_id: str, connector: str, state_hash: str, expires_at: datetime
    ) -> None: ...
    async def consume_state(self, account_id: str, connector: str, state_hash: str) -> bool: ...
    async def upsert_connection(self, **values: Any) -> dict[str, Any]: ...
    async def get_connection(self, account_id: str, connector: str) -> dict[str, Any] | None: ...
    async def get_connection_by_credential_id(
        self, credential_id: str
    ) -> dict[str, Any] | None: ...
    async def connected_by_connector(self, account_id: str) -> dict[str, str]: ...


class CredentialVaultPort(Protocol):
    async def store(self, account_id: str, req: Any, *, runtime_openable: bool = False) -> Any: ...
    async def reveal_secret(
        self, credential_id: str, account_id: str | None = None, *, runtime_openable: bool = False
    ) -> bytes: ...
    async def replace_secret(
        self, credential_id: str, account_id: str, secret: str, *, runtime_openable: bool = False
    ) -> Any: ...
    async def delete_credential(
        self, credential_id: str, account_id: str, *, force: bool = False
    ) -> None: ...
    async def workflows_using_credential(
        self, credential_id: str, account_id: str
    ) -> list[Any]: ...


# ── HTTP: the sole I/O owner for catalog-generated connection requests ────


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status_code: int
    body: bytes
    headers: dict[str, str]


class HttpExecutorPort(Protocol):
    async def execute(self, request: PreparedRequest, *, connector: str) -> HttpResponse: ...


class HttpExecutor:
    def __init__(self, timeout_sec: float = 15.0) -> None:
        self._timeout_sec = timeout_sec

    async def execute(self, request: PreparedRequest, *, connector: str) -> HttpResponse:
        try:
            async with (
                httpx.AsyncClient(timeout=self._timeout_sec, follow_redirects=False) as client,
                client.stream(
                    request.method,
                    request.url,
                    headers=request.headers,
                    params=request.params,
                    json=request.json_body,
                    data=request.form_body,
                ) as response,
            ):
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > _MAX_RESPONSE_BYTES:
                        raise ValueError("provider response exceeded size limit")
                result = HttpResponse(response.status_code, bytes(data), dict(response.headers))
        except httpx.HTTPError as exc:
            log.info(
                "connection_http_error",
                connector=connector,
                method=request.method,
                error=type(exc).__name__,
            )
            raise
        log.info(
            "connection_http_request",
            connector=connector,
            method=request.method,
            status=result.status_code,
        )
        return result


@dataclass(frozen=True, slots=True)
class RuntimeCredentialLease:
    """Decrypted, runtime-ready credentials for one connection.

    The vault is the single crypto custodian: it decrypts on lease and hands
    back **plaintext** here. OAuth / token-exchange return the access-token-only
    view (``refresh_token`` withheld — least privilege); credential connectors
    (api key / basic auth / portal) return their full decrypted field map. The
    runtime consumes ``credentials`` directly and does no decryption of its own.
    """

    credentials: dict[str, str]


class ConnectionService:
    def __init__(
        self,
        catalog: CatalogLookupPort,
        repository: ConnectionRepositoryPort,
        vault: CredentialVaultPort,
        executor: HttpExecutorPort,
        *,
        oauth_credentials: Any,
        redirect_uri: str,
        tester: ConnectionTesterPort | None = None,
    ) -> None:
        self._catalog = catalog
        self._repository = repository
        self._vault = vault
        self._executor = executor
        self._oauth_credentials = oauth_credentials
        self._redirect_uri = redirect_uri
        #: Provider credential testing (connector service). Absent → tests are
        #: reported as skipped rather than silently passing.
        self._tester = tester

    async def connection_ids(self, account_id: str) -> dict[str, str]:
        """connector -> connection id for plan compilation."""
        return await self._repository.connected_by_connector(account_id)

    async def describe(self, connector: str) -> ConnectionConfigOut:
        provider, spec, _ = await self._load(connector)
        connection_spec = ConnectionSpec.model_validate(spec)
        oauth = None
        if connection_spec.oauth is not None:
            oauth = {"scopes": connection_spec.oauth.scopes}
        return ConnectionConfigOut(
            connector=connector,
            provider=provider,
            kind=connection_spec.kind,
            fields=[field.model_dump(mode="json") for field in connection_spec.fields],
            oauth=oauth,
            handled_by_runtime_browser_flow=connection_spec.kind == "guided_login",
        )

    async def begin_connection(self, account_id: str, connector: str) -> BeginConnectionOut:
        _, _, connection = await self._load(connector)
        if not connection.lifecycle_owner():
            return BeginConnectionOut(status="not_applicable", handled_by_runtime_browser_flow=True)
        state = secrets.token_urlsafe(32)
        client_id, _ = self._provider_credentials(connector)
        attempt = ConnectAttempt(client_id=client_id, redirect_uri=self._redirect_uri, state=state)
        try:
            url = connection.redirect_url(attempt)
        except ValueError as exc:
            raise InvalidConnectionRequest(str(exc)) from exc
        if url is None:
            raise InvalidConnectionRequest("Only OAuth2 connectors can begin an authorization flow")
        await self._repository.save_state(
            account_id, connector, _hash_state(state), datetime.now(UTC) + _STATE_TTL
        )
        return BeginConnectionOut(status="pending", authorize_url=url)

    async def complete_connection(
        self,
        account_id: str,
        connector: str,
        *,
        code: str | None,
        state: str | None,
        fields: dict[str, str],
    ) -> ConnectionStatusOut:
        provider, spec, connection = await self._load(connector)
        if not connection.lifecycle_owner():
            return _browser_result(connector)
        # A code is only ever present on an OAuth redirect completion — gate its
        # CSRF state there, keyed on what the caller sent, not on connection kind.
        if code is not None and (
            not state
            or not await self._repository.consume_state(account_id, connector, _hash_state(state))
        ):
            raise InvalidConnectionState("Invalid or expired OAuth state")

        client_id, client_secret = self._provider_credentials(connector)
        submitted = _checked_fields(spec, fields)
        attempt = ConnectAttempt(
            submitted=submitted,
            code=code,
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=self._redirect_uri,
        )
        try:
            request = connection.complete(attempt)
        except ValueError as exc:
            raise InvalidConnectionRequest(str(exc)) from exc

        if request is not None:
            response = await self._executor.execute(request, connector=connector)
            if response.status_code < 200 or response.status_code >= 300:
                raise ConnectionValidationError(
                    _provider_reason(response.body, response.status_code)
                )
            try:
                parsed = connection.parse_tokens(_json_object(response.body))
            except ValueError as exc:
                raise ConnectionValidationError(str(exc)) from exc
            credentials = connection.finish_credentials(source=submitted, parsed=parsed)
        else:
            credentials = submitted

        credentials = _with_access_token_expiry(credentials)
        validation = await self._validate(connection, credentials, connector)
        if validation[0] == "failed":
            raise ConnectionValidationError(validation[2] or "Connection validation failed")

        secret_plaintext = json.dumps(credentials, separators=(",", ":"))
        credential = await self._vault.store(
            account_id,
            CredentialCreate(
                name=connector,
                credential_type=_credential_type(connection.kind()),
                secret=secret_plaintext,
            ),
            runtime_openable=not connection.is_backend_managed(),
        )
        row = await self._repository.upsert_connection(
            account_id=account_id,
            connector=connector,
            provider=provider,
            status="connected",
            credential_id=credential.id,
            validated=validation[1],
            validation_reason=validation[2],
        )
        return _status(row)

    async def validate_connection(self, account_id: str, connector: str) -> ConnectionStatusOut:
        _, _, connection = await self._load(connector)
        if not connection.lifecycle_owner():
            return _browser_result(connector)
        row = await self._require_connection(account_id, connector)
        credential_id = row.get("credential_id")
        if not isinstance(credential_id, str):
            raise ConnectionNotFoundError(f"Connector {connector!r} has no credential")
        credentials = await self._reveal_plaintext(connection, credential_id, account_id)
        result, validated, reason = await self._validate(connection, credentials, connector)
        updated = await self._repository.upsert_connection(
            **{
                **row,
                "status": "connected" if result != "failed" else "failed",
                "validated": validated,
                "validation_reason": reason,
            }
        )
        return _status(updated)

    async def refresh_connection(self, account_id: str, connector: str) -> ConnectionStatusOut:
        _, _, connection = await self._load(connector)
        if not connection.lifecycle_owner():
            return _browser_result(connector)
        row = await self._require_connection(account_id, connector)
        credential_id = row.get("credential_id")
        if not isinstance(credential_id, str):
            raise ConnectionNotFoundError(f"Connector {connector!r} has no credential")
        credentials = await self._reveal_plaintext(connection, credential_id, account_id)

        client_id, client_secret = self._provider_credentials(connector)
        attempt = ConnectAttempt(held=credentials, client_id=client_id, client_secret=client_secret)
        request = connection.renew(attempt)
        if request is None:
            return _noop_result(connector)

        response = await self._executor.execute(request, connector=connector)
        if response.status_code < 200 or response.status_code >= 300:
            raise ConnectionValidationError(_provider_reason(response.body, response.status_code))
        try:
            parsed = connection.parse_tokens(_json_object(response.body))
        except ValueError as exc:
            raise ConnectionValidationError(str(exc)) from exc
        merged = connection.finish_credentials(source=credentials, parsed=parsed)
        refreshed = _with_access_token_expiry(merged)

        await self._vault.replace_secret(
            credential_id,
            account_id,
            json.dumps(refreshed, separators=(",", ":")),
            runtime_openable=not connection.is_backend_managed(),
        )
        return ConnectionStatusOut(
            connector=connector,
            status="connected",
            credential_ref=credential_id,
            validated=bool(row.get("validated")),
            reason=row.get("validation_reason"),
            refreshed=True,
        )

    async def connection_usage(self, account_id: str, connector: str) -> ConnectionUsageOut:
        """Which workflows reference this connection's credential (the impact
        preview shown before a disconnect). Read-only — modifies nothing."""
        _, _, connection = await self._load(connector)
        if not connection.lifecycle_owner():
            return ConnectionUsageOut(connector=connector, in_use=False, workflows=[])
        row = await self._repository.get_connection(account_id, connector)
        credential_id = row.get("credential_id") if row is not None else None
        if not isinstance(credential_id, str):
            return ConnectionUsageOut(connector=connector, in_use=False, workflows=[])
        using = await self._vault.workflows_using_credential(credential_id, account_id)
        workflows = [
            WorkflowUsageOut(workflow_id=w.workflow_id, name=w.name, status=w.status)
            for w in using
        ]
        return ConnectionUsageOut(
            connector=connector, in_use=bool(workflows), workflows=workflows
        )

    async def revoke_connection(
        self, account_id: str, connector: str, *, force: bool = False
    ) -> ConnectionStatusOut:
        provider, _, connection = await self._load(connector)
        if not connection.lifecycle_owner():
            return _browser_result(connector)
        row = await self._repository.get_connection(account_id, connector)
        credential_id = row.get("credential_id") if row is not None else None
        if isinstance(credential_id, str):
            # force defaults False so a workflow actively using this credential
            # isn't silently broken: CredentialInUseError (a ConflictError → 409)
            # propagates and the caller shows the impact list. The user confirms
            # with force=true — we then delete ONLY the credential; the workflows
            # are never modified here (they'll just fail their next run until
            # reconnected — pausing/deleting them is a separate, later decision).
            await self._vault.delete_credential(credential_id, account_id, force=force)
        updated = await self._repository.upsert_connection(
            account_id=account_id,
            connector=connector,
            provider=provider,
            status="disconnected",
            credential_id=None,
            validated=False,
            validation_reason=None,
        )
        return _status(updated)

    async def runtime_status(self, account_id: str, connector: str) -> RuntimeConnectionStatusOut:
        """Return non-secret connection metadata to a scoped runtime."""
        row = await self._require_connection(account_id, connector)
        _, _, connection = await self._load(connector)
        return RuntimeConnectionStatusOut(
            connector=connector,
            connection_type=cast(
                Literal["oauth", "credential", "guided_login", "platform"],
                connection.to_spec().connection_type(),
            ),
            connected=row.get("status") == "connected",
            credential_ref=row.get("credential_id"),
        )

    async def runtime_credentials(self, account_id: str, connector: str) -> RuntimeCredentialLease:
        """Resolve one account-scoped connection for the runtime lease — the same
        decrypt path validate/refresh use. The vault decrypts and returns
        PLAINTEXT credentials:
        - OAuth / token-exchange = backend-managed; refreshed if near expiry, then
          returned as the ACCESS token only (refresh_token withheld — least privilege).
        - Credential (api key / basic auth / portal) = decrypted (key2 peeled +
          key1 unsealed, both inside the vault) to its full field map.
        The runtime consumes these directly and performs no decryption of its own.
        """
        row = await self._require_connection(account_id, connector)
        if row.get("status") != "connected":
            raise ConnectionNotFoundError(f"Connector {connector!r} is not connected")
        credential_id = row.get("credential_id")
        if not isinstance(credential_id, str):
            raise ConnectionNotFoundError(f"Connector {connector!r} has no credential")
        _, _, connection = await self._load(connector)
        credentials = await self._reveal_plaintext(connection, credential_id, account_id)

        if connection.is_backend_managed():
            if _token_needs_refresh(credentials):
                refreshed = await self.refresh_connection(account_id, connector)
                if refreshed.refreshed:
                    credentials = await self._reveal_plaintext(
                        connection, credential_id, account_id
                    )
            return RuntimeCredentialLease(credentials=_runtime_scoped(credentials))

        return RuntimeCredentialLease(credentials=credentials)

    async def runtime_credentials_by_id(self, connection_id: str) -> RuntimeCredentialLease:
        """Resolve the connection identified by an executor's opaque connection id."""
        row = await self._repository.get_connected_by_id(connection_id)
        if row is None:
            raise ConnectionNotFoundError(f"Connection {connection_id!r} not found")
        return await self.runtime_credentials(row["account_id"], row["connector"])

    # -- internals ----------------------------------------------------------

    async def _load(self, connector: str) -> tuple[str, dict[str, Any], ConnectionBase]:
        try:
            provider, spec = await self._catalog(connector)
        except LookupError as exc:
            raise ConnectorNotFoundError(str(exc)) from exc
        if spec is None:
            raise InvalidConnectionRequest(f"Connector {connector!r} has no connection_spec")
        try:
            parsed = ConnectionSpec.model_validate(spec)
            return provider, spec, ConnectionBase.from_spec(parsed)
        except (TypeError, ValueError) as exc:
            raise InvalidConnectionRequest(f"Invalid catalog connection_spec: {exc}") from exc

    def _provider_credentials(self, connector: str) -> tuple[str | None, str | None]:
        """A plain lookup — no longer raises. Whether these are actually required
        is CORE's call: OAuth2Connection.complete()/redirect_url() raise ValueError
        if they're needed and missing; api_key/basic_auth never look at them."""
        return self._oauth_credentials(connector)

    async def _require_connection(self, account_id: str, connector: str) -> dict[str, Any]:
        row = await self._repository.get_connection(account_id, connector)
        if row is None or row.get("status") == "disconnected":
            raise ConnectionNotFoundError(f"Connector {connector!r} is not connected")
        return row

    async def _reveal_plaintext(
        self, connection: ConnectionBase, credential_id: str, account_id: str
    ) -> dict[str, str]:
        """Decrypt a stored credential to plaintext — the single decrypt path used
        by validate, refresh, and the runtime lease. The vault peels its key2
        layer and, for non-backend-managed kinds, unseals key1 too."""
        raw = await self._vault.reveal_secret(
            credential_id, account_id, runtime_openable=not connection.is_backend_managed()
        )
        return _credentials(raw)

    async def _validate(
        self, connection: ConnectionBase, credentials: dict[str, str], connector: str
    ) -> tuple[str, bool, str | None]:
        """Ask the connector service whether this credential actually works.

        OAuth2 is decided here rather than sent: completing the code→token
        exchange already proved the credential, and Activepieces publishes no
        validate() for OAuth2 auth, so there is nothing for the piece to call.
        """
        if connection.kind() == "oauth2":
            return "ok", True, None

        if self._tester is not None:
            result = await self._tester.test(connector, credentials)
            if result.tested:
                if not result.valid:
                    return "failed", False, result.error
                return "ok", True, None
            untested_reason = result.error
        else:
            untested_reason = "no connection tester configured"

        # The piece published nothing to call. Fall back to the probe the
        # CATALOG declares (connection_spec.test) and run it ourselves — the
        # n8n model, where the credential definition owns its own test rather
        # than depending on a provider SDK to supply one. Roughly 43% of
        # Activepieces pieces have no validate(), so without this they are
        # stored unverified forever.
        return await self._declared_probe(connection, credentials, connector, untested_reason)

    async def _declared_probe(
        self,
        connection: ConnectionBase,
        credentials: dict[str, str],
        connector: str,
        untested_reason: str | None,
    ) -> tuple[str, bool, str | None]:
        request = connection.validation_request(credentials)
        if request is None:
            return "skipped", False, untested_reason or "no test declared"
        try:
            response = await self._executor.execute(request, connector=connector)
        except Exception as exc:  # noqa: BLE001 — reaching the provider IS the test
            # Could not reach the provider: that is not a verdict on the
            # credential, so it stays untested rather than being failed.
            return "skipped", False, f"connection test could not run: {exc}"
        if 200 <= response.status_code < 300:
            return "ok", True, None
        return "failed", False, _provider_reason(response.body, response.status_code)


#: Credential fields the backend keeps but the runtime must never receive — the
#: long-lived secrets that mint or re-mint access (never needed to *call* an API).
_RUNTIME_WITHHELD_FIELDS = frozenset({"refresh_token"})


def _runtime_scoped(credentials: dict[str, str]) -> dict[str, str]:
    """Least-privilege view of a connection's creds for the runtime lease:
    everything except the withheld long-lived secrets (see ``_RUNTIME_WITHHELD_FIELDS``)."""
    return {k: v for k, v in credentials.items() if k not in _RUNTIME_WITHHELD_FIELDS}


def _checked_fields(spec: dict[str, Any], supplied: dict[str, str]) -> dict[str, str]:
    parsed = ConnectionSpec.model_validate(spec)
    allowed = {field.name for field in parsed.fields}
    unexpected = set(supplied) - allowed
    if unexpected:
        raise InvalidConnectionRequest(
            f"Unexpected credential fields: {', '.join(sorted(unexpected))}"
        )
    missing = [
        field.name for field in parsed.fields if field.required and not supplied.get(field.name)
    ]
    if missing:
        raise InvalidConnectionRequest(f"Missing required credential fields: {', '.join(missing)}")
    if any(not isinstance(value, str) for value in supplied.values()):
        raise InvalidConnectionRequest("Credential field values must be strings")
    return dict(supplied)


def _json_object(body: bytes) -> dict[str, Any]:
    try:
        value = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValueError("Provider returned invalid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("Provider returned a non-object JSON response")
    return value


def _credentials(raw: bytes) -> dict[str, str]:
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise InvalidConnectionRequest("Stored credential material is invalid") from exc
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise InvalidConnectionRequest("Stored credential material is invalid")
    return value


def _with_access_token_expiry(credentials: dict[str, str]) -> dict[str, str]:
    """Persist a refreshable access-token deadline without exposing it to plans."""
    expires_in = credentials.get("expires_in")
    if expires_in is None:
        return credentials
    try:
        seconds = float(expires_in)
    except ValueError:
        return credentials
    if seconds <= 0:
        return credentials
    return {
        **credentials,
        "access_token_expires_at": (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(),
    }


def _token_needs_refresh(credentials: dict[str, str]) -> bool:
    value = credentials.get("access_token_expires_at")
    if not value:
        return False
    try:
        expires_at = datetime.fromisoformat(value)
    except ValueError:
        return False
    if expires_at.tzinfo is None:
        return False
    return datetime.now(UTC) >= expires_at - _TOKEN_REFRESH_SKEW


def _provider_reason(body: bytes, status: int) -> str:
    text = body.decode("utf-8", errors="replace").strip()
    if not text:
        return f"Provider returned HTTP {status}"
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        message = text
    else:
        message = _provider_message(payload) or f"Provider returned HTTP {status}"
    return " ".join(message.split())[:500]


def _provider_message(value: object) -> str | None:
    """Extract a readable provider error without exposing its raw JSON envelope."""
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        for key in ("message", "error_description", "detail", "error", "errors"):
            if key in value and (message := _provider_message(value[key])):
                return message
        return None
    if isinstance(value, list):
        messages = [message for item in value if (message := _provider_message(item))]
        return "; ".join(messages) if messages else None
    return None


def _credential_type(kind: str) -> CredentialType:
    return {
        "oauth2": CredentialType.oauth_token,
        "api_key": CredentialType.api_key,
        "basic": CredentialType.basic_auth,
        "token_exchange": CredentialType.api_key,
    }[kind]


def _hash_state(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def _status(row: dict[str, Any]) -> ConnectionStatusOut:
    return ConnectionStatusOut(
        connector=row["connector"],
        status=row["status"],
        credential_ref=row.get("credential_id"),
        validated=bool(row.get("validated")),
        reason=row.get("validation_reason"),
    )


def _browser_result(connector: str) -> ConnectionStatusOut:
    return ConnectionStatusOut(
        connector=connector,
        status="not_applicable",
        reason="handled by runtime browser flow",
        handled_by_runtime_browser_flow=True,
    )


def _noop_result(connector: str, *, reason: str = "refresh not applicable") -> ConnectionStatusOut:
    return ConnectionStatusOut(connector=connector, status="not_applicable", reason=reason)
