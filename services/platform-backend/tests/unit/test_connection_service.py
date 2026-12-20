"""Catalog-driven connection lifecycle tests; HTTP is always faked."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from repkate_backend.modules.integration_service.connections.service import (
    ConnectionService,
    ConnectionValidationError,
    HttpResponse,
    InvalidConnectionState,
    _provider_reason,
)
from repkate_backend.modules.integration_service.connections.tester import (
    ConnectionTestResult,
)
from repkate_backend.modules.integration_service.vault import CredentialInUseError

SLACK = {
    "kind": "api_key",
    "fields": [{"name": "api_key", "label": "Slack API key"}],
    "authenticate": {"kind": "header", "header": "Authorization", "template": "Bearer {api_key}"},
    "test": {"method": "GET", "url": "https://slack.example.test/auth.test", "expect_status": 200},
}
GMAIL = {
    "kind": "oauth2",
    "oauth": {
        "auth_url": "https://accounts.example.test/authorize",
        "token_url": "https://accounts.example.test/token",
        "scopes": ["mail.read"],
        "refresh": True,
    },
    "test": {"method": "GET", "url": "https://mail.example.test/profile", "expect_status": 200},
}
GST = {"kind": "guided_login"}
NO_TEST = {
    "kind": "api_key",
    "fields": [{"name": "api_key"}],
    "authenticate": {"kind": "header", "template": "Bearer {api_key}"},
}
SHIPROCKET = {
    "kind": "token_exchange",
    "fields": [{"name": "email"}, {"name": "password"}],
    "token_exchange": {
        "token_url": "https://shiprocket.example.test/login",
        "request_fields": {"email": "email", "password": "password"},
        "access_token_field": "token",
        "default_expires_in_seconds": 1,
    },
    "test": {
        "method": "GET",
        "url": "https://shiprocket.example.test/orders",
        "expect_status": 200,
    },
}


class FakeCatalog:
    def __init__(self) -> None:
        self.rows: dict[str, tuple[str, dict[str, Any]]] = {
            "slack": ("Slack", SLACK),
            "gmail": ("Gmail", GMAIL),
            "gst": ("GST", GST),
            "untested": ("Untested", NO_TEST),
            "shiprocket": ("Shiprocket", SHIPROCKET),
        }

    async def __call__(self, connector: str) -> tuple[str, dict[str, Any] | None]:
        if connector not in self.rows:
            raise LookupError(connector)
        return self.rows[connector]


class FakeRepository:
    def __init__(self) -> None:
        self.states: set[tuple[str, str, str]] = set()
        self.rows: dict[tuple[str, str], dict[str, Any]] = {}

    async def save_state(
        self, account_id: str, connector: str, state_hash: str, expires_at: object
    ) -> None:
        self.states.add((account_id, connector, state_hash))

    async def consume_state(self, account_id: str, connector: str, state_hash: str) -> bool:
        state = (account_id, connector, state_hash)
        if state not in self.states:
            return False
        self.states.remove(state)
        return True

    async def upsert_connection(self, **values: Any) -> dict[str, Any]:
        # The real repo assigns the id here; without it the fake cannot tell an
        # `id` lookup from a `credential_id` one, which is how they diverged.
        key = (values["account_id"], values["connector"])
        row = {**values, "id": self.rows.get(key, {}).get("id") or f"conn_{len(self.rows) + 1}"}
        self.rows[key] = row
        return dict(row)

    async def get_connection(self, account_id: str, connector: str) -> dict[str, Any] | None:
        row = self.rows.get((account_id, connector))
        return dict(row) if row is not None else None

    async def connected_by_connector(self, account_id: str) -> dict[str, str]:
        return {
            row["connector"]: row["id"]
            for row in self.rows.values()
            if row["account_id"] == account_id and row.get("status") == "connected"
        }

    async def get_connected_by_id(self, connection_id: str) -> dict[str, Any] | None:
        return next(
            (
                dict(row)
                for row in self.rows.values()
                if row.get("id") == connection_id and row.get("status") == "connected"
            ),
            None,
        )


class FakeVault:
    def __init__(self, *, raise_in_use: bool = False) -> None:
        self.values: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.delete_force_calls: list[bool] = []
        self.usage: list[Any] = []
        self.runtime_openable_calls: list[bool] = []
        self._raise_in_use = raise_in_use

    async def store(
        self, account_id: str, req: Any, *, runtime_openable: bool = False
    ) -> SimpleNamespace:
        # runtime_openable (key1 sealing) is a real vault's job now — this fake
        # stands in for the whole CredentialVaultPort, so it just records the
        # flag was passed correctly; it never seals/unseals anything itself.
        credential_id = f"cred-{len(self.values) + 1}"
        self.values[credential_id] = req.secret.encode()
        self.runtime_openable_calls.append(runtime_openable)
        return SimpleNamespace(id=credential_id)

    async def reveal_secret(
        self, credential_id: str, account_id: str | None = None, *, runtime_openable: bool = False
    ) -> bytes:
        return self.values[credential_id]

    async def replace_secret(
        self, credential_id: str, account_id: str, secret: str, *, runtime_openable: bool = False
    ) -> None:
        self.values[credential_id] = secret.encode()

    async def delete_credential(
        self, credential_id: str, account_id: str, *, force: bool = False
    ) -> None:
        self.delete_force_calls.append(force)
        if self._raise_in_use and not force:
            raise CredentialInUseError("Credential is used by 1 workflow(s): billing-sync.")
        self.deleted.append(credential_id)
        self.values.pop(credential_id, None)

    async def workflows_using_credential(self, credential_id: str, account_id: str) -> list[Any]:
        return list(self.usage)


class FakeExecutor:
    def __init__(self, *responses: HttpResponse) -> None:
        self.responses = list(responses)
        self.requests: list[Any] = []

    async def execute(self, request: Any, *, connector: str) -> HttpResponse:
        self.requests.append(request)
        return self.responses.pop(0)


def response(status: int, body: object = "") -> HttpResponse:
    data = json.dumps(body).encode() if isinstance(body, dict) else str(body).encode()
    return HttpResponse(status, data, {})


def test_provider_reason_extracts_nested_json_message() -> None:
    body = json.dumps(
        {
            "error": {
                "message": "Invalid OAuth access token - Cannot parse access token",
                "type": "OAuthException",
                "code": 190,
                "fbtrace_id": "trace-id",
            }
        }
    ).encode()

    assert _provider_reason(body, 401) == ("Invalid OAuth access token - Cannot parse access token")


class FakeTester:
    """Stands in for the connector service's POST /v1/connections/test.

    Provider credential testing lives in the Activepieces piece now, so the
    backend no longer issues the test request itself — these tests script the
    verdict per connector instead of scripting an HTTP response.
    """

    def __init__(self, results: dict[str, Any] | None = None) -> None:
        self._results = results or {}
        self.calls: list[tuple[str, dict[str, str]]] = []

    async def test(self, connector: str, credentials: dict[str, str]) -> ConnectionTestResult:
        self.calls.append((connector, credentials))
        scripted = self._results.get(connector)
        if isinstance(scripted, list):
            # A sequence: consecutive tests of the same connector can differ
            # (connect succeeds, a later re-validate finds the key revoked).
            return scripted.pop(0) if len(scripted) > 1 else scripted[0]
        return scripted or ConnectionTestResult(valid=True, tested=True)


def engine(
    *responses: HttpResponse,
    tests: dict[str, Any] | None = None,
) -> tuple[ConnectionService, FakeRepository, FakeVault, FakeExecutor]:
    repository = FakeRepository()
    vault = FakeVault()
    executor = FakeExecutor(*responses)
    service = ConnectionService(
        FakeCatalog(),
        repository,
        vault,
        executor,
        oauth_credentials=lambda _: ("client-id", "client-secret"),
        redirect_uri="https://api.example.test/callback",
        tester=FakeTester(tests),
    )
    return service, repository, vault, executor


@pytest.mark.asyncio
async def test_describe_reads_api_key_and_oauth2_catalog_specs() -> None:
    service, _, _, _ = engine()
    slack = await service.describe("slack")
    gmail = await service.describe("gmail")
    assert slack.kind == "api_key"
    assert slack.fields[0]["name"] == "api_key"
    assert gmail.kind == "oauth2"
    assert gmail.oauth == {"scopes": ["mail.read"]}


@pytest.mark.asyncio
async def test_oauth_happy_path_begin_complete_validates_and_stores() -> None:
    service, repository, vault, executor = engine(
        response(200, {"access_token": "access", "refresh_token": "refresh"}), response(200)
    )
    begin = await service.begin_connection("account-1", "gmail")
    state = parse_qs(urlsplit(begin.authorize_url or "").query)["state"][0]
    result = await service.complete_connection(
        "account-1", "gmail", code="code", state=state, fields={}
    )
    assert result.status == "connected" and result.validated
    assert len(vault.values) == 1
    assert [request.form_body["grant_type"] for request in executor.requests[:1]] == [
        "authorization_code"
    ]
    assert repository.rows[("account-1", "gmail")]["credential_id"] == result.credential_ref


@pytest.mark.asyncio
async def test_oauth2_is_never_test_called_because_the_exchange_is_the_proof() -> None:
    """A completed code→token exchange already proved the credential, and the
    Activepieces piece publishes no validate() for OAuth2 auth — so the connector
    service must not be asked, yet the connection still records as validated."""
    repository = FakeRepository()
    tester = FakeTester()
    service = ConnectionService(
        FakeCatalog(),
        repository,
        FakeVault(),
        FakeExecutor(response(200, {"access_token": "access", "refresh_token": "refresh"})),
        oauth_credentials=lambda _: ("client-id", "client-secret"),
        redirect_uri="https://api.example.test/callback",
        tester=tester,
    )
    begin = await service.begin_connection("account-1", "gmail")
    state = parse_qs(urlsplit(begin.authorize_url or "").query)["state"][0]

    result = await service.complete_connection(
        "account-1", "gmail", code="code", state=state, fields={}
    )
    await service.validate_connection("account-1", "gmail")

    assert tester.calls == []
    assert result.validated


@pytest.mark.asyncio
async def test_oauth_bad_state_and_exchange_failure_never_persist() -> None:
    service, _, vault, _ = engine(response(400, {"error": "bad code"}))
    with pytest.raises(InvalidConnectionState):
        await service.complete_connection(
            "account-1", "gmail", code="code", state="wrong", fields={}
        )
    begin = await service.begin_connection("account-1", "gmail")
    state = parse_qs(urlsplit(begin.authorize_url or "").query)["state"][0]
    with pytest.raises(ConnectionValidationError):
        await service.complete_connection("account-1", "gmail", code="code", state=state, fields={})
    assert vault.values == {}


@pytest.mark.asyncio
async def test_api_key_success_and_provider_unauthorized_do_not_store_invalid_key() -> None:
    service, _, vault, _ = engine()
    ok = await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "x"}
    )
    assert ok.validated and len(vault.values) == 1
    service, _, vault, _ = engine(
        tests={"slack": ConnectionTestResult(valid=False, tested=True, error="invalid key")}
    )
    with pytest.raises(ConnectionValidationError, match="invalid key"):
        await service.complete_connection(
            "account-1", "slack", code=None, state=None, fields={"api_key": "bad"}
        )
    assert vault.values == {}


@pytest.mark.asyncio
async def test_validate_failure_marks_connection_failed() -> None:
    service, repository, _, _ = engine(
        tests={
            "slack": [
                ConnectionTestResult(valid=True, tested=True),
                ConnectionTestResult(valid=False, tested=True, error="expired"),
            ]
        }
    )
    await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "x"}
    )
    result = await service.validate_connection("account-1", "slack")
    assert result.status == "failed" and not result.validated
    assert repository.rows[("account-1", "slack")]["status"] == "failed"


@pytest.mark.asyncio
async def test_refresh_updates_vault_and_revoke_clears_it() -> None:
    # Two provider calls only: the token exchange and the refresh. OAuth2 is not
    # test-called at all — the completed exchange is the proof.
    service, _, vault, _ = engine(
        response(200, {"access_token": "before", "refresh_token": "refresh"}),
        response(200, {"access_token": "after"}),
    )
    begin = await service.begin_connection("account-1", "gmail")
    state = parse_qs(urlsplit(begin.authorize_url or "").query)["state"][0]
    connected = await service.complete_connection(
        "account-1", "gmail", code="code", state=state, fields={}
    )
    refreshed = await service.refresh_connection("account-1", "gmail")
    assert refreshed.refreshed
    material = json.loads(vault.values[connected.credential_ref or ""].decode())
    assert material["access_token"] == "after"
    revoked = await service.revoke_connection("account-1", "gmail")
    assert revoked.status == "disconnected" and vault.deleted == [connected.credential_ref]


@pytest.mark.asyncio
async def test_revoke_connection_does_not_force_delete_the_credential() -> None:
    """revoke_connection must NOT force-delete: a workflow can be actively bound
    to this credential, and force=True silently breaks that workflow's next run
    with no warning. force=False lets CredentialInUseError surface instead."""
    service, _, vault, _ = engine(response(200))
    await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "secret"}
    )
    await service.revoke_connection("account-1", "slack")
    assert vault.delete_force_calls == [False]


@pytest.mark.asyncio
async def test_revoke_connection_surfaces_credential_in_use_instead_of_silently_deleting() -> None:
    repository = FakeRepository()
    vault = FakeVault(raise_in_use=True)
    executor = FakeExecutor(response(200))
    service = ConnectionService(
        FakeCatalog(),
        repository,
        vault,
        executor,
        oauth_credentials=lambda _: ("client-id", "client-secret"),
        redirect_uri="https://api.example.test/callback",
    )
    await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "secret"}
    )
    with pytest.raises(CredentialInUseError):
        await service.revoke_connection("account-1", "slack")
    # The connection row must NOT be marked disconnected if the credential delete
    # was rejected — the connection is still live, still using the credential.
    assert repository.rows[("account-1", "slack")]["status"] != "disconnected"


@pytest.mark.asyncio
async def test_connection_usage_lists_workflows_using_the_credential() -> None:
    """The impact preview the FE shows before disconnect: read-only, lists the
    workflows that reference this connection's credential (nothing modified)."""
    service, _, vault, _ = engine(response(200))
    await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "secret"}
    )
    vault.usage = [
        SimpleNamespace(workflow_id="wf_1", name="Daily GST", status="live"),
        SimpleNamespace(workflow_id="wf_2", name="Invoice sync", status="live"),
    ]
    usage = await service.connection_usage("account-1", "slack")
    assert usage.in_use is True
    assert [w.name for w in usage.workflows] == ["Daily GST", "Invoice sync"]
    # read-only: the credential must NOT have been deleted by a usage check
    assert vault.deleted == []


@pytest.mark.asyncio
async def test_connection_usage_empty_when_nothing_uses_it() -> None:
    service, _, vault, _ = engine(response(200))
    await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "secret"}
    )
    vault.usage = []
    usage = await service.connection_usage("account-1", "slack")
    assert usage.in_use is False and usage.workflows == []


@pytest.mark.asyncio
async def test_revoke_with_force_deletes_despite_in_use() -> None:
    """After the user sees the impact list and confirms, force=true deletes only
    the credential — even though a workflow references it. The workflow itself is
    never touched here (it will just fail its next run until reconnected)."""
    service, repository, vault, _ = engine(response(200))
    await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "secret"}
    )
    revoked = await service.revoke_connection("account-1", "slack", force=True)
    assert revoked.status == "disconnected"
    assert vault.delete_force_calls == [True]


@pytest.mark.asyncio
async def test_guided_login_and_no_test_are_explicit() -> None:
    # ``untested`` models a provider whose piece publishes no validate() — the
    # connector service reports tested=False and the connection stores unverified
    # rather than silently claiming it was checked.
    service, _, vault, _ = engine(
        tests={"untested": ConnectionTestResult(valid=True, tested=False)}
    )
    guided = await service.complete_connection("account-1", "gst", code=None, state=None, fields={})
    assert guided.handled_by_runtime_browser_flow and guided.status == "not_applicable"
    untested = await service.complete_connection(
        "account-1", "untested", code=None, state=None, fields={"api_key": "x"}
    )
    assert not untested.validated and untested.reason == "no test declared"
    assert len(vault.values) == 1


@pytest.mark.asyncio
async def test_runtime_credentials_resolve_account_connection() -> None:
    service, _, vault, _ = engine(response(200))
    await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "secret"}
    )
    status = await service.runtime_status("account-1", "slack")
    lease = await service.runtime_credentials("account-1", "slack")

    assert status.connected and status.connection_type == "credential"
    # Unified model: the backend is the single crypto custodian — it decrypts on
    # lease (peel key2 + unseal key1) and returns runtime-ready PLAINTEXT. The
    # runtime consumes lease.credentials directly and does no unsealing itself.
    assert lease.credentials == {"api_key": "secret"}


@pytest.mark.asyncio
async def test_runtime_credentials_resolve_opaque_connection_id() -> None:
    """The id the plan carries must be the id the executor can redeem.

    These are two different columns — the plan gets ``id``, the vault reference is
    ``credential_id`` — and resolving by the wrong one fails every connector step
    in every workflow with "connection not found".
    """
    service, _, _, _ = engine(response(200))
    await service.complete_connection(
        "account-1", "slack", code=None, state=None, fields={"api_key": "secret"}
    )

    planned = await service.connection_ids("account-1")
    lease = await service.runtime_credentials_by_id(planned["slack"])

    assert lease.credentials == {"api_key": "secret"}


def test_runtime_scoped_withholds_the_refresh_token() -> None:
    from repkate_backend.modules.integration_service.connections.service import (
        _runtime_scoped,
    )

    scoped = _runtime_scoped(
        {"access_token": "at-123", "refresh_token": "rt-SECRET", "token_type": "Bearer"}
    )
    assert scoped == {"access_token": "at-123", "token_type": "Bearer"}
    assert "refresh_token" not in scoped


@pytest.mark.asyncio
async def test_runtime_lease_never_hands_the_refresh_token_to_the_runtime() -> None:
    """Least privilege: the OAuth connection stores a refresh_token, but the runtime
    lease returns only the access token — the backend keeps + refreshes the rest."""
    service, _, vault, _ = engine(
        response(
            200,
            {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600},
        ),
        response(200),  # validation
    )
    begin = await service.begin_connection("account-1", "gmail")
    state = parse_qs(urlsplit(begin.authorize_url or "").query)["state"][0]
    connected = await service.complete_connection(
        "account-1", "gmail", code="code", state=state, fields={}
    )

    lease = await service.runtime_credentials("account-1", "gmail")

    # OAuth is backend-managed → the lease returns the scoped access-token view.
    assert lease.credentials is not None
    # the runtime sees the access token…
    assert lease.credentials.get("access_token") == "access"
    # …but the refresh token is withheld from it entirely.
    assert "refresh_token" not in lease.credentials
    # …while the backend's vault STILL holds the refresh token (for refreshing).
    stored = json.loads(vault.values[connected.credential_ref or ""].decode())
    assert stored["refresh_token"] == "refresh"


@pytest.mark.asyncio
async def test_runtime_lease_refreshes_an_expiring_token_exchange_connection() -> None:
    service, _, vault, executor = engine(
        response(200, {"token": "old-token"}),
        response(200, {"token": "new-token"}),
    )
    connected = await service.complete_connection(
        "account-1",
        "shiprocket",
        code=None,
        state=None,
        fields={"email": "ops@example.test", "password": "secret"},
    )

    lease = await service.runtime_credentials("account-1", "shiprocket")

    assert lease.credentials is not None
    assert lease.credentials["access_token"] == "new-token"
    assert executor.requests[0].json_body == {
        "email": "ops@example.test",
        "password": "secret",
    }
    material = json.loads(vault.values[connected.credential_ref or ""].decode())
    assert "access_token_expires_at" in material
