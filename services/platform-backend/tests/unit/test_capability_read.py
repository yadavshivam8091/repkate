"""CapabilityReadResolver: live dropdown options from the account's own data.

Fails closed at every stage — no registry entry, no connection, a client
error, an unrecognised output shape all return `None`, never a raise.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.capability_read import (
    CapabilityReadResolver,
)

_SLACK_REF = "connector.slack.slack_post_message"


class _FakeConnections:
    def __init__(self, mapping: dict[str, str] | None = None) -> None:
        self._mapping = mapping or {}

    async def connection_ids(self, account_id: str) -> dict[str, str]:
        return self._mapping


class _FakeClient:
    def __init__(self, output: dict[str, Any] | None) -> None:
        self._output = output
        self.calls: list[tuple[str, str]] = []

    async def call(
        self, capability_ref: str, *, connection_id: str, account_id: str
    ) -> dict[str, Any] | None:
        self.calls.append((capability_ref, connection_id))
        return self._output


@pytest.mark.asyncio
async def test_no_registry_entry_stays_a_text_box() -> None:
    resolver = CapabilityReadResolver(_FakeClient({}), _FakeConnections())

    options = await resolver.options_for("connector.gmail.read", "to", account_id="acct_1")

    assert options is None


@pytest.mark.asyncio
async def test_not_connected_yet_returns_none() -> None:
    resolver = CapabilityReadResolver(_FakeClient({"channels": []}), _FakeConnections({}))

    options = await resolver.options_for(_SLACK_REF, "channel", account_id="acct_1")

    assert options is None


@pytest.mark.asyncio
async def test_client_failure_returns_none() -> None:
    resolver = CapabilityReadResolver(
        _FakeClient(None), _FakeConnections({"connector_ref:slack": "conn_1"})
    )

    options = await resolver.options_for(_SLACK_REF, "channel", account_id="acct_1")

    assert options is None


@pytest.mark.asyncio
async def test_unrecognised_output_shape_returns_none() -> None:
    resolver = CapabilityReadResolver(
        _FakeClient({"channels": "not-a-list"}), _FakeConnections({"connector_ref:slack": "conn_1"})
    )

    options = await resolver.options_for(_SLACK_REF, "channel", account_id="acct_1")

    assert options is None


@pytest.mark.asyncio
async def test_returns_ids_not_names() -> None:
    """A picked NAME would be written verbatim into the workflow, but Slack's
    own step schema needs the channel id — so ids are what the dropdown offers."""
    output = {
        "channels": [
            {"id": "C0123ABCD", "name": "general"},
            {"id": "C0456EFGH", "name": "eng"},
        ]
    }
    resolver = CapabilityReadResolver(
        _FakeClient(output), _FakeConnections({"connector_ref:slack": "conn_1"})
    )

    options = await resolver.options_for(_SLACK_REF, "channel", account_id="acct_1")

    assert options == ["C0123ABCD", "C0456EFGH"]


@pytest.mark.asyncio
async def test_second_call_hits_the_cache_not_the_client() -> None:
    output = {"channels": [{"id": "C1", "name": "general"}]}
    client = _FakeClient(output)
    resolver = CapabilityReadResolver(client, _FakeConnections({"connector_ref:slack": "conn_1"}))

    first = await resolver.options_for(_SLACK_REF, "channel", account_id="acct_1")
    second = await resolver.options_for(_SLACK_REF, "channel", account_id="acct_1")

    assert first == second == ["C1"]
    assert len(client.calls) == 1
