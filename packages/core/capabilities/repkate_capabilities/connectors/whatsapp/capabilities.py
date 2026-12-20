"""WhatsApp Business Cloud API capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, PermanentError

from ...base import capability
from .connection import WhatsAppConnection
from .models import SendMessageOut, SendTemplateIn, SendTextIn


class WhatsAppConnector:
    category = "connector"
    name = "whatsapp"
    connection = WhatsAppConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Send a free-form WhatsApp message inside an allowed customer-service window.",
            use_for=["Send transactional updates when free-form WhatsApp messaging is permitted"],
            not_for=["Start an outbound conversation that requires an approved template"],
        ),
        tags=["whatsapp", "messaging", "notification"],
    )
    async def send_text(self, params: SendTextIn, ctx: Any) -> SendMessageOut:
        return await _send(
            ctx,
            params.recipient,
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": _recipient(params.recipient),
                "type": "text",
                "text": {"body": params.message, "preview_url": params.preview_url},
            },
        )

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Send an approved WhatsApp message template to a recipient.",
            use_for=[
                "Start outbound transactional WhatsApp conversations using approved templates"
            ],
            not_for=["Send unapproved marketing copy", "Read inbound WhatsApp messages"],
        ),
        tags=["whatsapp", "messaging", "template", "notification"],
    )
    async def send_template(self, params: SendTemplateIn, ctx: Any) -> SendMessageOut:
        template: dict[str, Any] = {
            "name": params.template_name,
            "language": {"code": params.language_code},
        }
        if params.components:
            template["components"] = params.components
        return await _send(
            ctx,
            params.recipient,
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": _recipient(params.recipient),
                "type": "template",
                "template": template,
            },
        )


async def _send(ctx: Any, recipient: str, body: dict[str, Any]) -> SendMessageOut:
    if ctx.connector_http is None:
        raise RuntimeError("runtime connector HTTP client is not configured")
    response = await ctx.connector_http.request(
        "whatsapp",
        ConnectorHttpRequest(
            method="POST",
            path="/{phone_number_id}/messages",
            credential_path_fields={"phone_number_id": "phone_number_id"},
            json_body=body,
            side_effecting=True,
        ),
        run_id=ctx.run_id,
    )
    payload = response.body
    if not isinstance(payload, dict):
        raise PermanentError("WhatsApp returned a non-object response")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages or not isinstance(messages[0], dict):
        raise PermanentError("WhatsApp response is missing the accepted message")
    message_id = messages[0].get("id")
    if not isinstance(message_id, str) or not message_id:
        raise PermanentError("WhatsApp response is missing the message id")
    status = messages[0].get("message_status")
    return SendMessageOut(
        message_id=message_id,
        recipient=_recipient(recipient),
        status=str(status or "accepted"),
    )


def _recipient(value: str) -> str:
    return value.removeprefix("+")
