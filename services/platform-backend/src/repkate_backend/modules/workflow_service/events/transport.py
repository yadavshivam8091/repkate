"""Live event transport — swappable pub/sub seam for the domain event bus.
Best-effort fan-out; missed frames recovered via Postgres catch-up read."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from repkate_backend.common.redis_client import create_redis_client
from repkate_backend.core.logging import get_logger
from repkate_backend.core.registry import Builder, Registry

if TYPE_CHECKING:
    from repkate_backend.core.config import Settings

log = get_logger(__name__)

Frame = dict[str, Any]


class SSEFormatter:
    @staticmethod
    def event(event: Frame) -> str:
        return f"data: {json.dumps(event)}\n\n"

    @staticmethod
    def keepalive() -> str:
        return ": keepalive\n\n"


@runtime_checkable
class EventTransportPort(Protocol):
    """Topic pub/sub for live envelopes. Every live subscriber to a topic gets
    every message published to it; delivery is best-effort (no persistence)."""

    async def publish(self, topic: str, message: Frame) -> None: ...

    async def subscribe(self, topic: str) -> asyncio.Queue[Frame | None]: ...

    async def unsubscribe(self, topic: str, queue: asyncio.Queue[Frame | None]) -> None: ...

    async def active_count(self, topic: str) -> int:
        """LOCAL subscriber count for ``topic`` (informational; not cluster-wide)."""
        ...

    async def aclose(self) -> None:
        """Release process-lifetime resources (called once on app shutdown)."""
        ...


@asynccontextmanager
async def topic_subscription(
    transport: EventTransportPort, topic: str
) -> AsyncIterator[asyncio.Queue[Frame | None]]:
    """Yield a subscriber queue for ``topic``, always unsubscribing on exit.

    The pub/sub analog of ``db.session.get_session``: the process-lifetime client
    (like the DB engine) stays open, while THIS scope (like a DB session) is
    opened per subscriber and guaranteed-closed — so a disconnected browser's
    connection is always released, even if the stream body raises."""
    queue = await transport.subscribe(topic)
    try:
        yield queue
    finally:
        await transport.unsubscribe(topic, queue)


class InProcessEventTransport:
    """Single-process pub/sub backed by asyncio queues (dev/tests).

    Correct only for one BE instance; use ``RedisEventTransport`` otherwise.
    """

    def __init__(self, *, queue_size: int = 256) -> None:
        self._queue_size = queue_size
        self._subscribers: dict[str, set[asyncio.Queue[Frame | None]]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def publish(self, topic: str, message: Frame) -> None:
        async with self._lock:
            subscribers = list(self._subscribers.get(topic, ()))
        for queue in subscribers:
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(message)

    async def subscribe(self, topic: str) -> asyncio.Queue[Frame | None]:
        queue: asyncio.Queue[Frame | None] = asyncio.Queue(maxsize=self._queue_size)
        async with self._lock:
            self._subscribers[topic].add(queue)
        return queue

    async def unsubscribe(self, topic: str, queue: asyncio.Queue[Frame | None]) -> None:
        async with self._lock:
            self._subscribers[topic].discard(queue)

    async def active_count(self, topic: str) -> int:
        async with self._lock:
            return len(self._subscribers.get(topic, ()))

    async def aclose(self) -> None:
        """End every open subscriber stream (sentinel), then drop them."""
        async with self._lock:
            queues = [q for qs in self._subscribers.values() for q in qs]
            self._subscribers.clear()
        for queue in queues:
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(None)


class RedisEventTransport:
    """Multi-instance pub/sub backed by Redis/Valkey (the real deployment).

    Each topic is a channel ``<prefix><topic>``. ``publish`` PUBLISHes a JSON
    envelope; ``subscribe`` opens a pub/sub listener that forwards envelopes into
    a local ``asyncio.Queue`` the SSE handler drains. Mirrors the chat plane's
    ``RedisPubSubPublisher`` so both planes fan out across pods identically.
    """

    def __init__(
        self, url: str, channel_prefix: str = "wf:event:", *, client: Any | None = None
    ) -> None:
        self._url = url
        self._prefix = channel_prefix
        self._client = client
        # queue id -> (pubsub, listener task, topic) — for teardown + local count.
        self._listeners: dict[int, tuple[Any, asyncio.Task[None], str]] = {}

    def _channel(self, topic: str) -> str:
        return f"{self._prefix}{topic}"

    async def _get_client(self) -> Any:
        if self._client is None:
            self._client = create_redis_client(self._url, decode_responses=True)
        return self._client

    async def publish(self, topic: str, message: Frame) -> None:
        client = await self._get_client()
        await client.publish(self._channel(topic), json.dumps(message))

    async def subscribe(self, topic: str) -> asyncio.Queue[Frame | None]:
        client = await self._get_client()
        pubsub = client.pubsub()
        await pubsub.subscribe(self._channel(topic))
        queue: asyncio.Queue[Frame | None] = asyncio.Queue(maxsize=256)

        async def _listen() -> None:
            try:
                async for message in pubsub.listen():
                    if message.get("type") != "message":
                        continue
                    try:
                        frame = json.loads(message["data"])
                    except (ValueError, TypeError):
                        continue
                    with contextlib.suppress(asyncio.QueueFull):
                        queue.put_nowait(frame)
            except asyncio.CancelledError:
                pass

        task = asyncio.create_task(_listen())
        self._listeners[id(queue)] = (pubsub, task, topic)
        return queue

    async def unsubscribe(self, topic: str, queue: asyncio.Queue[Frame | None]) -> None:
        entry = self._listeners.pop(id(queue), None)
        if entry is None:
            return
        pubsub, task, _topic = entry
        task.cancel()
        try:
            await pubsub.unsubscribe(self._channel(topic))
            await pubsub.aclose()
        except Exception as exc:  # noqa: BLE001 - teardown is best-effort
            log.warning(
                "workflow_event_transport_teardown_failed",
                topic=topic,
                error=str(exc),
                exception_type=type(exc).__name__,
            )

    async def active_count(self, topic: str) -> int:
        return sum(1 for _, _, t in self._listeners.values() if t == topic)

    async def aclose(self) -> None:
        """Tear down any leftover listeners + the shared pooled client (shutdown)."""
        for pubsub, task, _topic in list(self._listeners.values()):
            task.cancel()
            with contextlib.suppress(Exception):
                await pubsub.aclose()
        self._listeners.clear()
        if self._client is not None:
            with contextlib.suppress(Exception):
                await self._client.aclose()
            self._client = None


def _build_redis_transport(settings: Settings) -> EventTransportPort:
    url = settings.workflow_event_redis_url
    if not url:
        raise ValueError(
            "workflow_event_backend='redis' requires workflow_event_redis_url to be "
            "set (no localhost fallback). Set it in Settings/env, or use "
            "workflow_event_backend='memory' for single-process dev/tests."
        )
    return RedisEventTransport(
        url=url,
        channel_prefix=settings.workflow_event_channel_prefix,
    )


EVENT_TRANSPORT_REGISTRY: dict[str, Builder[EventTransportPort]] = {
    "memory": lambda _settings: InProcessEventTransport(),
    "redis": _build_redis_transport,
}

_registry: Registry[EventTransportPort] = Registry(
    "workflow event transport", EVENT_TRANSPORT_REGISTRY
)


def build_event_transport(settings: Settings) -> EventTransportPort:
    backend = getattr(settings, "workflow_event_backend", "memory")
    return _registry.build(backend, settings)
