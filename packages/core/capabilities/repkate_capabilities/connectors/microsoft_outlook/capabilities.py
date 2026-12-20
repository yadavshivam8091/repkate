"""Outlook native Microsoft Graph capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .connection import OutlookConnection
from .models import SendMailIn, SendMailOut


class OutlookConnector:
    category = "connector"
    name = "outlook"
    connection = OutlookConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Send an email through Outlook / Microsoft 365.",
            use_for=["Deliver a workflow report, invoice, or operational notification by email"],
            not_for=["Create a draft", "Read email", "Send a Slack message"],
        ),
        tags=["microsoft", "outlook", "email", "notification"],
    )
    async def send_mail(self, params: SendMailIn, ctx: Any) -> SendMailOut:
        if ctx.connector_http is None:
            raise RuntimeError("runtime connector HTTP client is not configured")
        recipients = [{"emailAddress": {"address": email}} for email in params.to]
        cc = [{"emailAddress": {"address": email}} for email in params.cc]
        await ctx.connector_http.request(
            "outlook",
            ConnectorHttpRequest(
                method="POST",
                path="/me/sendMail",
                json_body={
                    "message": {
                        "subject": params.subject,
                        "body": {"contentType": params.body_content_type, "content": params.body},
                        "toRecipients": recipients,
                        "ccRecipients": cc,
                    },
                    "saveToSentItems": True,
                },
                side_effecting=True,
                expected_statuses={202},
            ),
            run_id=ctx.run_id,
        )
        return SendMailOut()
