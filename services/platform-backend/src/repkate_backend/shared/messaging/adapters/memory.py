"""In-memory queue adapter — the null adapter for tests and local dev. Keeps streams in process memory so the app boots and tests run with no broker."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from repkate_backend.shared.messaging.streams import RUNTIME_DEADLETTER


@dataclass(slots=True)
class _QueueEntry:
    message_id: str
    message: dict[str, Any]
    idempotency_key: str
    attempt: int = 0
    group: str | None = None
    consumer: str | None = None
    leased_until: datetime | None = None
    last_error: str | None = None


class InMemoryQueueAdapter:
    """QueuePort backed by in-process dictionaries/deques."""

    def __init__(self) -> None:
        self._streams: dict[str, list[_QueueEntry]] = {}
        self._idempotency: dict[tuple[str, str], str] = {}
        self._counter = itertools.count(1)

    async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
        dedupe_key = (stream, idempotency_key)
        existing_id = self._idempotency.get(dedupe_key)
        if existing_id is not None:
            return existing_id

        message_id = f"memory-{next(self._counter)}"
        self._streams.setdefault(stream, []).append(
            _QueueEntry(
                message_id=message_id,
                message=dict(message),
                idempotency_key=idempotency_key,
            )
        )
        self._idempotency[dedupe_key] = message_id
        return message_id

    async def claim(
        self, stream: str, group: str, consumer: str, lease_sec: int
    ) -> dict[str, Any] | None:
        now = datetime.now(UTC)
        for entry in self._streams.get(stream, []):
            if entry.leased_until is not None and entry.leased_until > now:
                continue
            entry.attempt += 1
            entry.group = group
            entry.consumer = consumer
            entry.leased_until = now + timedelta(seconds=lease_sec)
            return {
                **entry.message,
                "__message_id": entry.message_id,
                "__attempt": entry.attempt,
                "__stream": stream,
                "__group": group,
            }
        return None

    async def ack(self, stream: str, message_id: str) -> bool:
        entries = self._streams.get(stream, [])
        for index, entry in enumerate(entries):
            if entry.message_id == message_id:
                del entries[index]
                return True
        return False

    async def renew_lease(self, stream: str, message_id: str, lease_sec: int) -> bool:
        entry = self._find(stream, message_id)
        if entry is None:
            return False
        entry.leased_until = datetime.now(UTC) + timedelta(seconds=lease_sec)
        return True

    async def retry(self, stream: str, message_id: str, reason: str) -> bool:
        entry = self._find(stream, message_id)
        if entry is None:
            return False
        entry.leased_until = None
        entry.consumer = None
        entry.last_error = reason
        return True

    async def deadletter(self, stream: str, message_id: str, reason: str) -> bool:
        entries = self._streams.get(stream, [])
        for index, entry in enumerate(entries):
            if entry.message_id != message_id:
                continue

            deadletter_message = {
                **entry.message,
                "__source_stream": stream,
                "__source_message_id": entry.message_id,
                "__attempt": entry.attempt,
                "__reason": reason,
            }
            deadletter_id = f"memory-{next(self._counter)}"
            self._streams.setdefault(RUNTIME_DEADLETTER, []).append(
                _QueueEntry(
                    message_id=deadletter_id,
                    message=deadletter_message,
                    idempotency_key=f"deadletter:{stream}:{message_id}",
                )
            )
            del entries[index]
            return True
        return False

    def _find(self, stream: str, message_id: str) -> _QueueEntry | None:
        for entry in self._streams.get(stream, []):
            if entry.message_id == message_id:
                return entry
        return None
