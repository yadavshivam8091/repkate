"""Amazon SES email notification delivery."""

from __future__ import annotations

from typing import Any

from ..models import NotificationChannel, NotificationProviderError
from ..ports import NotificationProviderRequest, NotificationProviderResult
from .base import BaseNotificationAdapter


class SesNotificationAdapter(BaseNotificationAdapter):
    """Send email through the AWS SDK credential chain."""

    supported_channel = NotificationChannel.email

    def __init__(self, region: str = "us-east-1", from_email: str | None = None) -> None:
        self._region = region
        self._from_email = from_email

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        self._validate_channel(request)
        if not self._from_email:
            raise self._not_configured()
        try:
            import aioboto3
        except ImportError as exc:
            raise NotificationProviderError(
                "ses_dependency_missing",
                "Amazon SES support is not installed",
                retryable=False,
            ) from exc

        subject = str(
            request.payload_json.get("subject") or request.template_key.replace("_", " ").title()
        )
        session: Any = aioboto3.Session()
        try:
            async with session.client("ses", region_name=self._region) as client:
                response = await client.send_email(
                    Source=self._from_email,
                    Destination={"ToAddresses": [request.recipient]},
                    Message={
                        "Subject": {"Data": subject, "Charset": "UTF-8"},
                        "Body": {
                            "Text": {"Data": self._message_text(request), "Charset": "UTF-8"}
                        },
                    },
                    Tags=[{"Name": "repkate_delivery_id", "Value": request.delivery_id}],
                )
        except Exception as exc:
            raise NotificationProviderError(
                "ses_delivery_failed", "Amazon SES delivery failed", retryable=True
            ) from exc
        message_ref = str(response.get("MessageId") or "")
        if not message_ref:
            raise NotificationProviderError(
                "ses_missing_message_id", "Amazon SES did not return a message ID", retryable=True
            )
        return NotificationProviderResult(message_reference=message_ref)
