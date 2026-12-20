"""Provider adapter and signed callback contract tests."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from typing import cast

import httpx
import pytest

from repkate_backend.modules.notification_service.adapters.routing import (
    RoutingNotificationProvider,
)
from repkate_backend.modules.notification_service.adapters.slack import (
    SlackNotificationAdapter,
)
from repkate_backend.modules.notification_service.adapters.sms import SmsNotificationAdapter
from repkate_backend.modules.notification_service.adapters.whatsapp import (
    WhatsAppNotificationAdapter,
)
from repkate_backend.modules.notification_service.models import (
    NotificationChannel,
    NotificationDeliveryStatus,
)
from repkate_backend.modules.notification_service.ports import (
    NotificationProviderPort,
    NotificationProviderRequest,
)
from repkate_backend.modules.notification_service.repository import (
    NotificationRepository,
)
from repkate_backend.modules.notification_service.service import (
    NotificationService,
)


def request(channel: NotificationChannel, recipient: str) -> NotificationProviderRequest:
    return NotificationProviderRequest(
        delivery_id="ntf_123",
        channel=channel,
        recipient=recipient,
        template_key="workflow_completed",
        payload_json={"text": "GST report is ready"},
        workflow_output_ids=("file_123",),
    )


@pytest.mark.asyncio
async def test_slack_adapter_sends_message() -> None:
    async def handler(incoming: httpx.Request) -> httpx.Response:
        assert incoming.headers["Authorization"] == "Bearer secret"
        payload = json.loads(incoming.content)
        assert payload["channel"] == "C123"
        assert payload["text"] == "GST report is ready"
        return httpx.Response(200, json={"ok": True, "ts": "17123.45"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = SlackNotificationAdapter("secret", client=client)
        result = await adapter.send(request(NotificationChannel.slack, "C123"))

    assert result.message_reference == "17123.45"


@pytest.mark.asyncio
async def test_whatsapp_adapter_sends_text() -> None:
    async def handler(incoming: httpx.Request) -> httpx.Response:
        assert incoming.url.path.endswith("/phone-1/messages")
        payload = json.loads(incoming.content)
        assert payload["to"] == "14155552671"
        return httpx.Response(200, json={"messages": [{"id": "wamid.123"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = WhatsAppNotificationAdapter("secret", "phone-1", client=client)
        result = await adapter.send(request(NotificationChannel.whatsapp, "+14155552671"))

    assert result.message_reference == "wamid.123"


@pytest.mark.asyncio
async def test_twilio_adapter_sends_sms() -> None:
    async def handler(incoming: httpx.Request) -> httpx.Response:
        assert incoming.url.path.endswith("/Accounts/AC123/Messages.json")
        assert b"GST+report+is+ready" in incoming.content
        return httpx.Response(201, json={"sid": "SM123"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = SmsNotificationAdapter("AC123", "token", "+14155550000", client=client)
        result = await adapter.send(request(NotificationChannel.sms, "+14155552671"))

    assert result.message_reference == "SM123"


@pytest.mark.asyncio
async def test_routing_provider_dispatches_by_channel() -> None:
    adapter = WhatsAppNotificationAdapter(None, None)
    provider = RoutingNotificationProvider(
        {"whatsapp": cast(NotificationProviderPort, adapter)}
    )

    with pytest.raises(Exception, match="not configured"):
        await provider.send(request(NotificationChannel.whatsapp, "+14155552671"))


class CallbackRepository:
    def __init__(self) -> None:
        self.calls: list[tuple[str, NotificationDeliveryStatus]] = []

    async def apply_provider_status(
        self,
        provider_message_reference: str,
        *,
        status: NotificationDeliveryStatus,
        occurred_at: datetime,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> bool:
        _ = occurred_at, error_code, error_message
        self.calls.append((provider_message_reference, status))
        return True


@pytest.mark.asyncio
async def test_whatsapp_callback_requires_signature_and_reduces_status() -> None:
    repository = CallbackRepository()
    service = NotificationService(
        cast(NotificationRepository, repository),
        cast(NotificationProviderPort, RoutingNotificationProvider({})),
    )
    body = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {"value": {"statuses": [{"id": "wamid.123", "status": "delivered"}]}}
                    ]
                }
            ]
        }
    ).encode()
    signature = "sha256=" + hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()

    result = await service.process_whatsapp_callback(body, signature, "app-secret")

    assert result.accepted == 1
    assert repository.calls == [("wamid.123", NotificationDeliveryStatus.delivered)]
