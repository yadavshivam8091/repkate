"""Provider-neutral outbound notification delivery contract."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .models import NotificationChannel


@dataclass(frozen=True, slots=True)
class NotificationProviderRequest:
    """Sanitized provider request containing references, never file bytes or secrets."""

    delivery_id: str
    channel: NotificationChannel
    recipient: str
    template_key: str
    payload_json: dict[str, object]
    workflow_output_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NotificationProviderResult:
    """Stable provider acknowledgement returned after accepted delivery."""

    message_reference: str


@runtime_checkable
class NotificationProviderPort(Protocol):
    """Delivers platform messages through a provider-specific adapter."""

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        """Deliver a notification and return the provider message reference."""
        ...



