"""SMTP email notification delivery."""

from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage

from ..models import NotificationChannel, NotificationProviderError
from ..ports import NotificationProviderRequest, NotificationProviderResult
from .base import BaseNotificationAdapter


class SmtpNotificationAdapter(BaseNotificationAdapter):
    """Send email through an authenticated SMTP relay."""

    supported_channel = NotificationChannel.email

    def __init__(
        self,
        host: str | None = None,
        port: int = 587,
        username: str | None = None,
        password: str | None = None,
        from_email: str | None = None,
        *,
        starttls: bool = True,
        timeout_sec: float = 15.0,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from_email = from_email
        self._starttls = starttls
        self._timeout_sec = timeout_sec

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        self._validate_channel(request)
        if not self._host or not self._from_email:
            raise self._not_configured()
        return await asyncio.to_thread(self._send_sync, request)

    def _send_sync(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        host = self._host
        if host is None:  # narrowed by send(); defensive for direct calls
            raise self._not_configured()
        message = EmailMessage()
        message["From"] = self._from_email
        message["To"] = request.recipient
        message["Subject"] = str(
            request.payload_json.get("subject") or request.template_key.replace("_", " ").title()
        )
        message["X-Repkate-Delivery-ID"] = request.delivery_id
        message.set_content(self._message_text(request))
        try:
            with smtplib.SMTP(host, self._port, timeout=self._timeout_sec) as server:
                if self._starttls:
                    server.starttls()
                if self._username and self._password:
                    server.login(self._username, self._password)
                refused = server.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            raise NotificationProviderError(
                "smtp_transport_error", "SMTP delivery failed", retryable=True
            ) from exc
        if refused:
            raise NotificationProviderError(
                "smtp_recipient_refused", "SMTP recipient was refused", retryable=False
            )
        return NotificationProviderResult(
            message_reference=message["Message-ID"] or request.delivery_id
        )
