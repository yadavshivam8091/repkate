"""Slack Web API notification delivery."""

from __future__ import annotations

import httpx

from ..models import NotificationChannel, NotificationProviderError
from ..ports import NotificationProviderRequest, NotificationProviderResult
from .base import BaseNotificationAdapter


class SlackNotificationAdapter(BaseNotificationAdapter):
    """Send account-approved messages with a configured Slack bot token."""

    supported_channel = NotificationChannel.slack

    def __init__(
        self,
        token: str | None,
        *,
        timeout_sec: float = 15.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._token = token
        self._timeout_sec = timeout_sec
        self._client = client

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        self._validate_channel(request)
        if not self._token:
            raise self._not_configured()
        client = self._client or httpx.AsyncClient(timeout=self._timeout_sec)
        owns_client = self._client is None
        try:
            response = await client.post(
                "https://slack.com/api/chat.postMessage",
                headers={"Authorization": f"Bearer {self._token}"},
                json={
                    "channel": request.recipient,
                    "text": self._message_text(request),
                    "metadata": {
                        "event_type": "repkate_notification",
                        "event_payload": {"delivery_id": request.delivery_id},
                    },
                },
            )
        except httpx.RequestError as exc:
            raise NotificationProviderError(
                "slack_transport_error", "Slack delivery transport failed", retryable=True
            ) from exc
        finally:
            if owns_client:
                await client.aclose()
        if not response.is_success:
            raise self._provider_error("slack", response)
        payload = self._json_object(response, "slack")
        if payload.get("ok") is not True:
            code = str(payload.get("error") or "rejected")
            raise NotificationProviderError(
                f"slack_{code}", "Slack rejected the delivery request", retryable=False
            )
        message_ref = str(payload.get("ts") or "")
        if not message_ref:
            raise NotificationProviderError(
                "slack_missing_message_id", "Slack did not return a message ID", retryable=True
            )
        return NotificationProviderResult(message_reference=message_ref)
