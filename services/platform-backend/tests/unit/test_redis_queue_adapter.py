from __future__ import annotations

import itertools
from typing import Any, cast

import pytest

from repkate_backend.core.config import Settings
from repkate_backend.shared.messaging.adapters import build_queue
from repkate_backend.shared.messaging.adapters.redis import RedisStreamsQueueAdapter
from repkate_backend.shared.messaging.streams import RUNTIME_DEADLETTER


class FakeRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.streams: dict[str, list[tuple[str, dict[bytes, bytes]]]] = {}
        self.pending: set[tuple[str, str, str]] = set()
        self.counter = itertools.count(1)

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def set(
        self, key: str, value: str, nx: bool = False, ex: int | None = None
    ) -> bool:
        # ``ex`` (TTL seconds) is accepted to mirror real redis; the fake doesn't
        # expire keys, which is fine for these unit tests.
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    async def xadd(self, stream: str, fields: dict[bytes, bytes]) -> str:
        message_id = f"{next(self.counter)}-0"
        self.streams.setdefault(stream, []).append((message_id, fields))
        return message_id

    async def xdel(self, stream: str, message_id: str) -> int:
        entries = self.streams.get(stream, [])
        before = len(entries)
        self.streams[stream] = [
            (entry_id, fields) for entry_id, fields in entries if entry_id != message_id
        ]
        return before - len(self.streams[stream])

    async def xgroup_create(
        self,
        stream: str,
        group: str,
        id: str = "0",
        mkstream: bool = False,
    ) -> bool:
        _ = (group, id)
        if mkstream:
            self.streams.setdefault(stream, [])
        return True

    async def xautoclaim(
        self,
        stream: str,
        group: str,
        consumer: str,
        min_idle_time: int,
        start_id: str = "0-0",
        count: int = 1,
    ) -> list[Any]:
        _ = (stream, group, consumer, min_idle_time, start_id, count)
        return ["0-0", []]

    async def xreadgroup(
        self,
        group: str,
        consumer: str,
        streams: dict[str, str],
        count: int = 1,
        block: int = 1000,
    ) -> list[tuple[str, list[tuple[str, dict[bytes, bytes]]]]]:
        _ = (count, block)
        stream = next(iter(streams))
        for message_id, fields in self.streams.get(stream, []):
            pending_key = (stream, group, message_id)
            if pending_key in self.pending:
                continue
            self.pending.add(pending_key)
            return [(stream, [(message_id, fields)])]
        return []

    async def xack(self, stream: str, group: str, message_id: str) -> int:
        pending_key = (stream, group, message_id)
        if pending_key not in self.pending:
            return 0
        self.pending.remove(pending_key)
        return 1

    async def xclaim(
        self,
        stream: str,
        group: str,
        consumer: str,
        min_idle_time: int,
        message_ids: list[str],
    ) -> list[tuple[str, dict[bytes, bytes]]]:
        _ = (group, consumer, min_idle_time)
        return [
            (message_id, fields)
            for message_id, fields in self.streams.get(stream, [])
            if message_id in message_ids
        ]

    async def xrange(
        self,
        stream: str,
        min: str,
        max: str,
        count: int = 1,
    ) -> list[tuple[str, dict[bytes, bytes]]]:
        _ = (max, count)
        return [
            (message_id, fields)
            for message_id, fields in self.streams.get(stream, [])
            if message_id == min
        ]


def make_adapter() -> RedisStreamsQueueAdapter:
    return RedisStreamsQueueAdapter(
        "redis://test",
        key_prefix="repkate:test",
        client=cast(Any, FakeRedis()),
    )


@pytest.mark.asyncio
async def test_redis_queue_publish_is_idempotent() -> None:
    queue = make_adapter()

    first = await queue.publish("runs:requested", {"runId": "run_123"}, "idem-1")
    second = await queue.publish("runs:requested", {"runId": "run_123"}, "idem-1")

    assert first == second
    assert queue._dedupe_key("runs:requested", "idem-1") == (
        "repkate:test:queue:idempotency:runs:requested:idem-1"
    )
    assert queue._stream_key("runs:requested") == "repkate:test:stream:runs:requested"


@pytest.mark.asyncio
async def test_redis_queue_claim_and_ack() -> None:
    queue = make_adapter()
    message_id = await queue.publish("runs:requested", {"runId": "run_123"}, "idem-1")

    claimed = await queue.claim("runs:requested", "runtime_master", "consumer-1", 30)

    assert claimed is not None
    assert claimed["runId"] == "run_123"
    assert claimed["__message_id"] == message_id
    assert claimed["__attempt"] == 1
    assert await queue.ack("runs:requested", message_id) is True
    assert await queue.claim("runs:requested", "runtime_master", "consumer-1", 30) is None


@pytest.mark.asyncio
async def test_redis_queue_retry_clones_message_with_next_attempt() -> None:
    queue = make_adapter()
    message_id = await queue.publish("runs:requested", {"runId": "run_123"}, "idem-1")
    claimed = await queue.claim("runs:requested", "runtime_master", "consumer-1", 30)

    assert claimed is not None
    assert await queue.retry("runs:requested", message_id, "planned failure") is True

    retried = await queue.claim("runs:requested", "runtime_master", "consumer-1", 30)
    assert retried is not None
    assert retried["runId"] == "run_123"
    assert retried["__message_id"] != message_id
    assert retried["__attempt"] == 2


@pytest.mark.asyncio
async def test_redis_queue_deadletter_moves_message() -> None:
    queue = make_adapter()
    message_id = await queue.publish("runs:requested", {"runId": "run_123"}, "idem-1")
    claimed = await queue.claim("runs:requested", "runtime_master", "consumer-1", 30)

    assert claimed is not None
    assert await queue.deadletter("runs:requested", message_id, "planned failure") is True

    deadletter = await queue.claim(RUNTIME_DEADLETTER, "admin", "consumer-1", 30)
    assert deadletter is not None
    assert deadletter["runId"] == "run_123"
    assert deadletter["__source_stream"] == "runs:requested"
    assert deadletter["__source_message_id"] == message_id
    assert deadletter["__reason"] == "planned failure"


def test_build_queue_passes_redis_pool_and_namespace_settings() -> None:
    queue = build_queue(
        Settings(
            queue_backend="redis",
            queue_url="redis://localhost:6379/4",
            queue_key_prefix="repkate:ci",
            queue_redis_max_connections=7,
        )
    )

    assert isinstance(queue, RedisStreamsQueueAdapter)
    assert queue._url == "redis://localhost:6379/4"
    assert queue._key_prefix == "repkate:ci"
    assert queue._max_connections == 7
