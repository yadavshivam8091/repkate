"""Queue adapter family + factory. ``QUEUE_REGISTRY`` maps a backend name to a builder; ``build_queue`` selects one"""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.registry import Builder, Registry
from repkate_backend.shared.messaging.adapters.memory import InMemoryQueueAdapter
from repkate_backend.shared.messaging.adapters.rabbitmq import RabbitMQQueueAdapter
from repkate_backend.shared.messaging.adapters.redis import RedisStreamsQueueAdapter

if TYPE_CHECKING:
    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

# Short backend name -> builder. Builders take Settings and return a QueuePort.
QUEUE_REGISTRY: dict[str, Builder[QueuePort]] = {
    "redis": lambda settings: RedisStreamsQueueAdapter(
        settings.queue_url,
        key_prefix=settings.queue_key_prefix,
        max_connections=settings.queue_redis_max_connections,
    ),
    "rabbitmq": lambda settings: RabbitMQQueueAdapter(settings.queue_url),
    "memory": lambda settings: InMemoryQueueAdapter(),
}

_registry: Registry[QueuePort] = Registry("queue", QUEUE_REGISTRY)


def build_queue(settings: Settings) -> QueuePort:
    """Build the queue adapter selected by ``settings.queue_backend``."""
    return _registry.build(settings.queue_backend, settings)
