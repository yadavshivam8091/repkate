"""Redis Streams queue adapter (also speaks Valkey — same protocol).

The default V1 backend. Uses consumer groups (``XREADGROUP``), pending-entry
lists for leases (``XCLAIM``/``XACK``), and ``XADD`` for publish/dead-letter.
Implements :class:`~repkate_backend.shared.messaging.ports.QueuePort`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import redis.asyncio as redis
from redis.exceptions import ResponseError

from repkate_backend.common.redis_client import create_redis_client
from repkate_backend.shared.messaging.adapters.base import BaseQueueAdapter
from repkate_backend.shared.messaging.streams import RUNTIME_DEADLETTER


class RedisStreamsQueueAdapter(BaseQueueAdapter):
    """QueuePort backed by Redis/Valkey Streams."""

    #: How long a publish-dedupe key lives. It only needs to outlive a producer's
    #: retry window; without an expiry these keys accumulate forever (one per
    #: message ever published) and become the dominant Redis footprint.
    _DEDUPE_TTL_SEC = 86_400  # 24h

    def __init__(
        self,
        url: str,
        *,
        key_prefix: str = "repkate:local",
        max_connections: int = 20,
        client: redis.Redis | None = None,
    ) -> None:
        self._url = url
        self._key_prefix = key_prefix.strip(":")
        self._max_connections = max_connections
        self._client = client
        self._groups_ready: set[tuple[str, str]] = set()
        self._claimed_groups: dict[tuple[str, str], str] = {}
        self._claimed_attempts: dict[tuple[str, str], int] = {}

    @property
    def client(self) -> redis.Redis:
        """Return a lazily-created Redis client (Streams need raw bytes)."""
        if self._client is None:
            self._client = create_redis_client(
                self._url,
                decode_responses=False,
                max_connections=self._max_connections,
            )
        return self._client

    async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
        stream_key = self._stream_key(stream)
        dedupe_key = self._dedupe_key(stream, idempotency_key)
        existing = await self.client.get(dedupe_key)
        if existing is not None:
            return self._to_text(existing)

        message_id = self._to_text(
            await self.client.xadd(
                stream_key,
                {
                    b"payload": self._serialize(message),
                    b"idempotency_key": idempotency_key.encode("utf-8"),
                    b"attempt": b"0",
                },
            )
        )
        stored = await self.client.set(
            dedupe_key, message_id, nx=True, ex=self._DEDUPE_TTL_SEC
        )
        if stored:
            return message_id

        existing_after_race = await self.client.get(dedupe_key)
        await self.client.xdel(stream_key, message_id)
        return self._to_text(existing_after_race or message_id)

    async def claim(
        self, stream: str, group: str, consumer: str, lease_sec: int
    ) -> dict[str, Any] | None:
        stream_key = self._stream_key(stream)
        await self._ensure_group(stream_key, group)

        stale: Any = await self.client.xautoclaim(
            stream_key,
            group,
            consumer,
            min_idle_time=lease_sec * 1000,
            start_id="0-0",
            count=1,
        )
        stale_messages = self._xautoclaim_messages(stale)
        if stale_messages:
            return self._claimed_message(stream_key, stream, group, stale_messages[0])

        response: Any = await self.client.xreadgroup(
            group,
            consumer,
            streams={stream_key: ">"},
            count=1,
            block=1000,
        )
        if not response:
            return None

        _stream_name, messages = response[0]
        if not messages:
            return None
        return self._claimed_message(stream_key, stream, group, messages[0])

    async def ack(self, stream: str, message_id: str) -> bool:
        stream_key = self._stream_key(stream)
        group = self._claimed_groups.get((stream_key, message_id))
        if group is None:
            return False
        acked = await self.client.xack(stream_key, group, message_id)
        if acked:
            await self.client.xdel(stream_key, message_id)
            self._claimed_groups.pop((stream_key, message_id), None)
            self._claimed_attempts.pop((stream_key, message_id), None)
        return bool(acked)

    async def renew_lease(self, stream: str, message_id: str, lease_sec: int) -> bool:
        stream_key = self._stream_key(stream)
        group = self._claimed_groups.get((stream_key, message_id))
        if group is None:
            return False
        claimed = await self.client.xclaim(
            stream_key,
            group,
            "lease-renewal",
            min_idle_time=0,
            message_ids=[message_id],
        )
        return bool(claimed)

    async def retry(self, stream: str, message_id: str, reason: str) -> bool:
        stream_key = self._stream_key(stream)
        group = self._claimed_groups.get((stream_key, message_id))
        if group is None:
            return False

        entry = await self._entry(stream_key, message_id)
        if entry is None:
            return False

        attempt = self._claimed_attempts.get((stream_key, message_id), 1)
        payload = self._payload(entry)
        retry_id = await self.client.xadd(
            stream_key,
            {
                b"payload": self._serialize(payload),
                b"idempotency_key": self._field_text(entry, b"idempotency_key").encode("utf-8"),
                b"attempt": str(attempt).encode("utf-8"),
                b"last_error": reason.encode("utf-8"),
            },
        )
        acked = await self.client.xack(stream_key, group, message_id)
        if not acked:
            await self.client.xdel(stream_key, retry_id)
            return False

        await self.client.xdel(stream_key, message_id)
        self._claimed_groups.pop((stream_key, message_id), None)
        self._claimed_attempts.pop((stream_key, message_id), None)
        return True

    async def deadletter(self, stream: str, message_id: str, reason: str) -> bool:
        stream_key = self._stream_key(stream)
        group = self._claimed_groups.get((stream_key, message_id))
        if group is None:
            return False

        entry = await self._entry(stream_key, message_id)
        if entry is None:
            return False

        attempt = self._claimed_attempts.get((stream_key, message_id), 1)
        payload = {
            **self._payload(entry),
            "__source_stream": stream,
            "__source_message_id": message_id,
            "__attempt": attempt,
            "__reason": reason,
        }
        await self.client.xadd(
            self._stream_key(RUNTIME_DEADLETTER),
            {
                b"payload": self._serialize(payload),
                b"idempotency_key": f"deadletter:{stream}:{message_id}".encode(),
                b"attempt": str(attempt).encode("utf-8"),
            },
        )
        acked = await self.client.xack(stream_key, group, message_id)
        if not acked:
            return False

        await self.client.xdel(stream_key, message_id)
        self._claimed_groups.pop((stream_key, message_id), None)
        self._claimed_attempts.pop((stream_key, message_id), None)
        return True

    async def _ensure_group(self, stream: str, group: str) -> None:
        key = (stream, group)
        if key in self._groups_ready:
            return
        try:
            await self.client.xgroup_create(stream, group, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise
        self._groups_ready.add(key)

    async def _entry(
        self,
        stream: str,
        message_id: str,
    ) -> Mapping[bytes | str, bytes | str] | None:
        rows: Any = await self.client.xrange(stream, min=message_id, max=message_id, count=1)
        if not rows:
            return None
        _row_id, fields = rows[0]
        return cast(Mapping[bytes | str, bytes | str], fields)

    def _claimed_message(
        self,
        stream: str,
        public_stream: str,
        group: str,
        row: tuple[Any, Any],
    ) -> dict[str, Any]:
        message_id = self._to_text(row[0])
        fields = cast(Mapping[bytes | str, bytes | str], row[1])
        attempt = int(self._field_text(fields, b"attempt") or "0") + 1
        self._claimed_groups[(stream, message_id)] = group
        self._claimed_attempts[(stream, message_id)] = attempt
        return {
            **self._payload(fields),
            "__message_id": message_id,
            "__attempt": attempt,
            "__stream": public_stream,
            "__group": group,
        }

    def _payload(self, fields: Mapping[bytes | str, bytes | str]) -> dict[str, Any]:
        payload = fields.get(b"payload") or fields.get("payload")
        if payload is None:
            raise ValueError("Redis stream entry is missing payload")
        return self._deserialize(self._to_bytes(payload))

    def _field_text(self, fields: Mapping[bytes | str, bytes | str], key: bytes) -> str:
        value = fields.get(key) or fields.get(key.decode())
        if value is None:
            return ""
        return self._to_text(value)

    def _xautoclaim_messages(
        self,
        response: Any,
    ) -> list[tuple[Any, Any]]:
        if not response:
            return []
        if isinstance(response, (list, tuple)) and len(response) >= 2:
            messages = response[1]
            if isinstance(messages, list):
                return messages
        return []

    def _dedupe_key(self, stream: str, idempotency_key: str) -> str:
        return f"{self._key_prefix}:queue:idempotency:{stream}:{idempotency_key}"

    def _stream_key(self, stream: str) -> str:
        return f"{self._key_prefix}:stream:{stream}"

    def _to_text(self, value: bytes | str) -> str:
        if isinstance(value, bytes):
            return value.decode("utf-8")
        return value

    def _to_bytes(self, value: bytes | str) -> bytes:
        if isinstance(value, bytes):
            return value
        return value.encode("utf-8")
