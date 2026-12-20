"""Shared validation for channel-specific notification provider adapters."""

from __future__ import annotations

from typing import Any

import httpx

from ..models import NotificationChannel, NotificationProviderError
from ..ports import NotificationProviderRequest


class BaseNotificationAdapter:
    """Provider adapter helper that prevents accidental cross-channel dispatch."""

    supported_channel: NotificationChannel

    def _validate_channel(self, request: NotificationProviderRequest) -> None:
        if request.channel != self.supported_channel:
            raise NotificationProviderError(
                "unsupported_channel",
                f"Provider does not support {request.channel.value} delivery",
                retryable=False,
            )

    def _not_configured(self) -> NotificationProviderError:
        return NotificationProviderError(
            "provider_not_configured",
            f"{self.supported_channel.value} provider is not configured",
            retryable=False,
        )

    @staticmethod
    def _message_text(request: NotificationProviderRequest) -> str:
        for key in ("text", "message", "summary"):
            value = request.payload_json.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return request.template_key.replace("_", " ").strip().capitalize()

    @staticmethod
    def _provider_error(provider: str, response: httpx.Response) -> NotificationProviderError:
        retryable = response.status_code == 429 or response.status_code >= 500
        return NotificationProviderError(
            f"{provider}_http_{response.status_code}",
            f"{provider} rejected the delivery request",
            retryable=retryable,
        )

    @staticmethod
    def _json_object(response: httpx.Response, provider: str) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise NotificationProviderError(
                f"{provider}_invalid_response",
                f"{provider} returned an invalid response",
                retryable=True,
            ) from exc
        if not isinstance(payload, dict):
            raise NotificationProviderError(
                f"{provider}_invalid_response",
                f"{provider} returned an invalid response",
                retryable=True,
            )
        return payload
