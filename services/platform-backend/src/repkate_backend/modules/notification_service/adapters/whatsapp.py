"""Meta WhatsApp Cloud API notification delivery."""

from __future__ import annotations

import httpx

from ..models import NotificationChannel, NotificationProviderError
from ..ports import NotificationProviderRequest, NotificationProviderResult
from .base import BaseNotificationAdapter


class WhatsAppNotificationAdapter(BaseNotificationAdapter):
    """Send text messages through the Meta WhatsApp Cloud API."""

    supported_channel = NotificationChannel.whatsapp

    def __init__(
        self,
        access_token: str | None = None,
        phone_number_id: str | None = None,
        *,
        graph_api_version: str = "v22.0",
        timeout_sec: float = 15.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._access_token = access_token
        self._phone_number_id = phone_number_id
        self._graph_api_version = graph_api_version
        self._timeout_sec = timeout_sec
        self._client = client

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        self._validate_channel(request)
        if not self._access_token or not self._phone_number_id:
            raise self._not_configured()
        client = self._client or httpx.AsyncClient(timeout=self._timeout_sec)
        owns_client = self._client is None
        try:
            response = await client.post(
                "https://graph.facebook.com/"
                f"{self._graph_api_version}/{self._phone_number_id}/messages",
                headers={"Authorization": f"Bearer {self._access_token}"},
                json={
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    "to": request.recipient.lstrip("+"),
                    "type": "text",
                    "text": {"preview_url": False, "body": self._message_text(request)},
                },
            )
        except httpx.RequestError as exc:
            raise NotificationProviderError(
                "whatsapp_transport_error",
                "WhatsApp delivery transport failed",
                retryable=True,
            ) from exc
        finally:
            if owns_client:
                await client.aclose()
        if not response.is_success:
            raise self._provider_error("whatsapp", response)
        payload = self._json_object(response, "whatsapp")
        messages = payload.get("messages")
        message_ref = ""
        if isinstance(messages, list) and messages and isinstance(messages[0], dict):
            message_ref = str(messages[0].get("id") or "")
        if not message_ref:
            raise NotificationProviderError(
                "whatsapp_missing_message_id",
                "WhatsApp did not return a message ID",
                retryable=True,
            )
        return NotificationProviderResult(message_reference=message_ref)
