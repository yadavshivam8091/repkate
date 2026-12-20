"""QueuePort — the broker-agnostic queue interface ("Java interface"). Services and workers depend on this Protocol, never on a concrete broker. The"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class QueuePort(Protocol):
    """Renewable-lease queue with at-least-once delivery and dead-lettering."""

    async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
        """Publish ``message`` to ``stream``; dedupe on ``idempotency_key``. Returns message id."""
        ...

    async def claim(
        self, stream: str, group: str, consumer: str, lease_sec: int
    ) -> dict[str, Any] | None:
        """Claim the next message for ``consumer`` with a renewable lease.

        Returned messages include reserved queue metadata keys:
        ``__message_id`` and ``__attempt``. Business handlers should receive
        these keys stripped.
        """
        ...

    async def ack(self, stream: str, message_id: str) -> bool:
        """Acknowledge successful processing of ``message_id``."""
        ...

    async def renew_lease(self, stream: str, message_id: str, lease_sec: int) -> bool:
        """Extend the lease on an in-flight message."""
        ...

    async def retry(self, stream: str, message_id: str, reason: str) -> bool:
        """Return a message to the stream for another attempt."""
        ...

    async def deadletter(self, stream: str, message_id: str, reason: str) -> bool:
        """Move an exhausted message to the dead-letter stream."""
        ...
