"""Deterministic in-memory notification provider for local development and tests."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from ..models import NotificationProviderError
from ..ports import NotificationProviderRequest, NotificationProviderResult


class FakeNotificationProvider:
    """Records provider requests and returns stable references without credentials."""

    def __init__(self, failures: Iterable[NotificationProviderError] = ()) -> None:
        self.sent: list[NotificationProviderRequest] = []
        self._failures = deque(failures)

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        self.sent.append(request)
        if self._failures:
            raise self._failures.popleft()
        return NotificationProviderResult(
            message_reference=f"fake:{request.channel.value}:{request.delivery_id}"
        )

    def fail_next(self, error: NotificationProviderError) -> None:
        """Queue a deterministic failure for the next provider call."""
        self._failures.append(error)
