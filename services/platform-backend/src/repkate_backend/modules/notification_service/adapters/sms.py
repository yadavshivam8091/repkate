"""Twilio SMS notification delivery."""

from __future__ import annotations

import httpx

from ..models import NotificationChannel, NotificationProviderError
from ..ports import NotificationProviderRequest, NotificationProviderResult
from .base import BaseNotificationAdapter


class SmsNotificationAdapter(BaseNotificationAdapter):
    """Send SMS messages through Twilio's Messages API."""

    supported_channel = NotificationChannel.sms

    def __init__(
        self,
        account_sid: str | None = None,
        auth_token: str | None = None,
        from_number: str | None = None,
        *,
        timeout_sec: float = 15.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._account_sid = account_sid
        self._auth_token = auth_token
        self._from_number = from_number
        self._timeout_sec = timeout_sec
        self._client = client

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        self._validate_channel(request)
        if not self._account_sid or not self._auth_token or not self._from_number:
            raise self._not_configured()
        client = self._client or httpx.AsyncClient(timeout=self._timeout_sec)
        owns_client = self._client is None
        try:
            response = await client.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{self._account_sid}/Messages.json",
                auth=(self._account_sid, self._auth_token),
                data={
                    "To": request.recipient,
                    "From": self._from_number,
                    "Body": self._message_text(request),
                },
            )
        except httpx.RequestError as exc:
            raise NotificationProviderError(
                "twilio_transport_error", "SMS delivery transport failed", retryable=True
            ) from exc
        finally:
            if owns_client:
                await client.aclose()
        if not response.is_success:
            raise self._provider_error("twilio", response)
        payload = self._json_object(response, "twilio")
        message_ref = str(payload.get("sid") or "")
        if not message_ref:
            raise NotificationProviderError(
                "twilio_missing_message_id", "Twilio did not return a message ID", retryable=True
            )
        return NotificationProviderResult(message_reference=message_ref)
