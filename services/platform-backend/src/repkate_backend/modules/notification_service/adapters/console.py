"""Console notification provider for local development."""

from __future__ import annotations

from repkate_backend.core.logging import get_logger

from ..ports import NotificationProviderRequest, NotificationProviderResult
from .fake import FakeNotificationProvider

log = get_logger(__name__)


class ConsoleNotificationAdapter(FakeNotificationProvider):
    """Credential-free provider that records calls and logs only safe identifiers."""

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        result = await super().send(request)
        log.info(
            "notification_console_delivery",
            notification_id=request.delivery_id,
            channel=request.channel.value,
            workflow_output_ids=list(request.workflow_output_ids),
        )
        return result
