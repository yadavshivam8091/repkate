"""The store contract (INTERFACE_SPEC_V2 §3) and what the adapter needs from others.

Google Sheets and Airtable differ only in catalog metadata; no provider name
appears in code. Everything the adapter reaches for outside this module comes
in as a Protocol resolved off ``app.state`` at register().
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from ..spec.contracts import StoreLocation

__all__ = ["StoreLocation", "StoreRow", "StoreUnavailable", "StorePort"]


@dataclass(frozen=True, slots=True)
class StoreRow:
    """One row as the store holds it: its key (row id or row number) and its columns."""

    key: str
    fields: dict[str, Any]


class StoreUnavailable(Exception):
    """The store could not be read or written. The message is a plain sentence
    for a person ("Google Sheets didn't answer"), never a provider trace."""


@runtime_checkable
class StorePort(Protocol):
    async def list_rows(
        self, location: StoreLocation, *, account_id: str, cursor: str | None, limit: int
    ) -> tuple[list[StoreRow], str | None]: ...

    async def get_row(
        self, location: StoreLocation, key: str, *, account_id: str
    ) -> StoreRow | None: ...

    async def add_row(
        self, location: StoreLocation, values: dict[str, Any], *, account_id: str,
        refresh: bool = True,
    ) -> str | None: ...

    async def update_row(
        self, location: StoreLocation, key: str, values: dict[str, Any], *, account_id: str,
        refresh: bool = True,
    ) -> StoreRow | None: ...

    async def key_stable(self, store: str) -> bool:
        """Whether this store's row key survives rows being added or removed —
        catalog metadata, by connector id or the plain words for it."""
        ...

    def forget(self, location: StoreLocation) -> None:
        """Drop the cached rows. A press on many rows writes with
        `refresh=False` and calls this once at the end."""


# ── What the adapter needs from other modules ───────────────────────────────


@runtime_checkable
class StoreCatalogPort(Protocol):
    """Catalog actions of one provider; each carries `.capability_ref`,
    `.display_name` and the `.store` metadata this adapter is driven by."""

    async def provider_actions(self, provider: str) -> list[Any]: ...

    async def get_action(self, capability_ref: str) -> Any | None: ...


@runtime_checkable
class ConnectionIdPort(Protocol):
    async def connection_ids(self, account_id: str) -> dict[str, str]: ...


@runtime_checkable
class ConnectorCallPort(Protocol):
    """`POST /v1/execute` on the connector service; None on any failure."""

    async def call(
        self,
        capability_ref: str,
        *,
        connection_id: str,
        account_id: str,
        input: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None: ...
