"""Live options for a step parameter, from the account's own connected data.

"Which Slack channel?" is a text box today because nothing calls Slack to find
out. This is the resolver AUTHORING_PATHS.md names as P4's known ceiling: a
small, explicit registry says which read-class capability answers which
field, and this module calls it through the same connector service every
workflow run already uses — never a raw HTTP capability, never a write.

The registry is a closed, hand-curated dict on purpose, matching this
codebase's own pattern for a mapping that grows one entry at a time
(`_INBOX_KINDS`, `SECTION_BODIES`): there is no way to infer "this field's
options come from that other capability" from a schema alone, and guessing
would be worse than a text box that is honest about not knowing.

Fails closed, always: no registry entry, no connection, a network error, an
unrecognised output shape — every one of these returns ``None``, and the
caller's existing text-input question stands unchanged. A user must never see
a dropdown that silently has no options because a lookup failed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from repkate_backend.core.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class OptionsSource:
    """Which read capability answers this field, and how to read its output."""

    #: The read-class capability to call — never validated here as `read`;
    #: that is the registry author's responsibility, same as any other
    #: hand-curated mapping in this codebase.
    read_capability_ref: str
    #: Resolves this field's connection — the account must already be
    #: connected to it, same requirement the write step itself has.
    provider_ref: str
    #: Path to the list inside the read capability's output, e.g. ("channels",).
    items_path: tuple[str, ...]
    #: The field written into the workflow as the answer.
    value_field: str
    #: Captured now, unused until `ClarificationItem` carries a label
    #: alongside each value — see `_extract`'s docstring.
    label_field: str


#: capability_ref -> field name -> where its options come from.
#: One entry to start: the concrete case this feature exists for, verified
#: against a real chat-authored workflow and the real `slack_list_channels`
#: output shape (2026-08-15).
OPTIONS_SOURCES: dict[str, dict[str, OptionsSource]] = {
    "connector.slack.slack_post_message": {
        "channel": OptionsSource(
            read_capability_ref="connector.slack.slack_list_channels",
            provider_ref="connector_ref:slack",
            items_path=("channels",),
            value_field="id",
            label_field="name",
        ),
    },
}


class ConnectionIdPort(Protocol):
    """This account's connector -> connection id — the same lookup the deploy
    pipeline uses to stamp credentials into a workflow before it runs."""

    async def connection_ids(self, account_id: str) -> dict[str, str]: ...


class CapabilityReadClient:
    """Calls ``POST /v1/execute`` on the connector service — the same
    synchronous invocation path a workflow run itself uses, just for a read
    capability instead of a step.
    """

    def __init__(
        self, base_url: str, *, timeout_sec: float = 15.0, service_token: str | None = None
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_sec = timeout_sec
        self._service_token = service_token

    async def call(
        self,
        capability_ref: str,
        *,
        connection_id: str,
        account_id: str,
        input: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        headers = {"Authorization": f"Bearer {self._service_token}"} if self._service_token else {}
        try:
            async with httpx.AsyncClient(timeout=self._timeout_sec) as client:
                response = await client.post(
                    f"{self._base_url}/v1/execute",
                    json={
                        "capability": capability_ref,
                        "capability_version": "1",
                        "connection_id": connection_id,
                        "input": input or {},
                        "account_id": account_id,
                    },
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            log.warning(
                "capability_read_unreachable", capability_ref=capability_ref, error=str(exc)
            )
            return None
        if response.status_code != 200:
            log.warning(
                "capability_read_failed",
                capability_ref=capability_ref,
                status_code=response.status_code,
                message=_error_message(response),
            )
            return None
        body: Any = response.json()
        return body if isinstance(body, dict) else None


def _error_message(response: httpx.Response) -> str:
    """The connector service's own `message`, or the raw body when it has none."""
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    return str(body.get("message") or body)[:200] if isinstance(body, dict) else str(body)[:200]


class _TTLCache:
    """Process-local, nothing more. Read options are visible per-account data,
    not secrets, so the only cost of a stale entry is a channel that was
    renamed five minutes ago — cheap to accept for the read of not hammering
    the connector service on every card render.

    ponytail: single-process dict, lost on restart, not shared across
    replicas. Move to Valkey if this needs to survive either.
    """

    def __init__(self, ttl_sec: float = 300.0) -> None:
        self._ttl_sec = ttl_sec
        self._entries: dict[tuple[str, str], tuple[float, list[str]]] = {}

    def get(self, key: tuple[str, str]) -> list[str] | None:
        hit = self._entries.get(key)
        if hit is None:
            return None
        expires_at, value = hit
        if expires_at < time.monotonic():
            del self._entries[key]
            return None
        return value

    def set(self, key: tuple[str, str], value: list[str]) -> None:
        self._entries[key] = (time.monotonic() + self._ttl_sec, value)


class CapabilityReadResolver:
    """The one thing a caller needs: live options for a field, or ``None``
    when there is nothing to show for it — never a guess, never a raise."""

    def __init__(self, client: CapabilityReadClient, connections: ConnectionIdPort) -> None:
        self._client = client
        self._connections = connections
        self._cache = _TTLCache()

    async def options_for(
        self, capability_ref: str, field: str, *, account_id: str
    ) -> list[str] | None:
        source = OPTIONS_SOURCES.get(capability_ref, {}).get(field)
        if source is None:
            return None  # the common case — most fields have no dynamic source

        connection_id = (await self._connections.connection_ids(account_id)).get(
            source.provider_ref
        )
        if connection_id is None:
            # Not connected yet — that is a separate question (`from_connection`),
            # answered elsewhere. This field just stays a text box until it is.
            return None

        cache_key = (source.read_capability_ref, connection_id)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        output = await self._client.call(
            source.read_capability_ref, connection_id=connection_id, account_id=account_id
        )
        options = self._extract(output, source)
        if options:
            self._cache.set(cache_key, options)
        return options or None

    @staticmethod
    def _extract(output: dict[str, Any] | None, source: OptionsSource) -> list[str]:
        """The VALUE each item resolves to, not its label.

        `ClarificationItem.options` is a flat `list[str]` where the picked
        string becomes the answer verbatim — there is no separate value/label
        pair on the wire today. Slack's own step schema needs the channel ID
        (`"Resolve a #name to an ID first"`), so the id is what must be written
        into the workflow regardless of what the picker shows.

        Known ceiling, stated rather than hidden: until `ClarificationItem`
        carries labels alongside values, this dropdown shows raw ids
        (`C0123ABCD`), not names (`#general`). The workflow ends up correct
        either way; only the picker's readability is the open part.
        """
        if output is None:
            return []
        items: Any = output
        for key in source.items_path:
            if not isinstance(items, dict):
                return []
            items = items.get(key)
        if not isinstance(items, list):
            return []
        values: list[str] = []
        for item in items:
            if isinstance(item, dict) and isinstance(item.get(source.value_field), str):
                values.append(item[source.value_field])
        return values
