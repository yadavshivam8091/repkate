"""RabbitMQ queue adapter (alternative broker). Demonstrates the swap story: selecting ``QUEUE_BACKEND=rabbitmq`` routes every"""

from __future__ import annotations

from typing import Any

from repkate_backend.shared.messaging.adapters.base import BaseQueueAdapter


class RabbitMQQueueAdapter(BaseQueueAdapter):
    """QueuePort backed by RabbitMQ (quorum queues + manual ack)."""

    def __init__(self, url: str) -> None:
        self._url = url

    async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
        raise NotImplementedError

    async def claim(
        self, stream: str, group: str, consumer: str, lease_sec: int
    ) -> dict[str, Any] | None:
        raise NotImplementedError

    async def ack(self, stream: str, message_id: str) -> bool:
        raise NotImplementedError

    async def renew_lease(self, stream: str, message_id: str, lease_sec: int) -> bool:
        raise NotImplementedError

    async def retry(self, stream: str, message_id: str, reason: str) -> bool:
        raise NotImplementedError

    async def deadletter(self, stream: str, message_id: str, reason: str) -> bool:
        raise NotImplementedError
