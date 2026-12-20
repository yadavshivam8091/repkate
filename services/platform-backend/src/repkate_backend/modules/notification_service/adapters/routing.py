"""Channel-aware notification provider routing."""

from __future__ import annotations

from ..models import NotificationProviderError
from ..ports import (
    NotificationProviderPort,
    NotificationProviderRequest,
    NotificationProviderResult,
)


class RoutingNotificationProvider:
    """Route each delivery to the configured adapter for its channel."""

    def __init__(self, providers: dict[str, NotificationProviderPort]) -> None:
        self._providers = providers

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        provider = self._providers.get(request.channel.value)
        if provider is None:
            raise NotificationProviderError(
                "provider_not_configured",
                f"{request.channel.value} provider is not configured",
                retryable=False,
            )
        return await provider.send(request)
