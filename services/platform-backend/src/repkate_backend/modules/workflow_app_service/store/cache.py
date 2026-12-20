"""Short-lived per-store row cache (INTERFACE_SPEC_V2 §12: 60 s, refreshed on any write)."""

from __future__ import annotations

import time

from ..spec.contracts import StoreLocation
from .ports import StoreRow

_Key = tuple[str, tuple[tuple[str, str], ...]]


def _key(location: StoreLocation) -> _Key:
    return (
        location.connector,
        tuple(sorted(location.params.items())) + tuple(sorted(location.names.items())),
    )


class RowsCache:
    """Caches the FULL row list per store; pages are sliced from it, so every
    cursor of one section shares a single read.

    ponytail: process-local dict, lost on restart, not shared across replicas.
    Move to Valkey if either matters.
    """

    def __init__(self, ttl_sec: float = 60.0) -> None:
        self._ttl_sec = ttl_sec
        self._entries: dict[_Key, tuple[float, list[StoreRow]]] = {}
        self._resolved: dict[tuple[str, _Key], tuple[float, dict[str, str]]] = {}

    def get(self, location: StoreLocation) -> list[StoreRow] | None:
        hit = self._entries.get(_key(location))
        if hit is None:
            return None
        expires_at, rows = hit
        if expires_at < time.monotonic():
            del self._entries[_key(location)]
            return None
        return rows

    def set(self, location: StoreLocation, rows: list[StoreRow]) -> None:
        self._entries[_key(location)] = (time.monotonic() + self._ttl_sec, rows)

    def invalidate(self, location: StoreLocation) -> None:
        self._entries.pop(_key(location), None)

    # ── name → id resolutions, per account (a sheet name is not global) ──────

    def resolved(self, account_id: str, location: StoreLocation) -> dict[str, str] | None:
        hit = self._resolved.get((account_id, _key(location)))
        if hit is None or hit[0] < time.monotonic():
            return None
        return hit[1]

    def remember(self, account_id: str, location: StoreLocation, params: dict[str, str]) -> None:
        self._resolved[account_id, _key(location)] = (time.monotonic() + self._ttl_sec, params)
