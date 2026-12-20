"""Double-press guard: the same key answers with the same receipt instead of
acting twice."""

from __future__ import annotations

import time
from typing import Any


class SeenKeys:
    """ponytail: process-local dict with a TTL and a hard cap — a double press
    lands on one worker within seconds. Move to Valkey if presses ever need to
    dedupe across replicas or survive a restart."""

    def __init__(self, ttl_sec: float = 300.0, limit: int = 2000) -> None:
        self._ttl_sec = ttl_sec
        self._limit = limit
        self._entries: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        hit = self._entries.get(key)
        if hit is None:
            return None
        expires_at, value = hit
        if expires_at < time.monotonic():
            del self._entries[key]
            return None
        return value

    def put(self, key: str, value: Any) -> None:
        if len(self._entries) >= self._limit:
            self._sweep()
        self._entries[key] = (time.monotonic() + self._ttl_sec, value)

    def _sweep(self) -> None:
        now = time.monotonic()
        self._entries = {k: v for k, v in self._entries.items() if v[0] >= now}
        if len(self._entries) >= self._limit:
            self._entries.clear()
