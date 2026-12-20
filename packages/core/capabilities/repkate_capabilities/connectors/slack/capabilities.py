"""Slack capability implementations."""

from __future__ import annotations

from typing import Any

from repkate_contracts import (
    CapabilityIntent,
    ConnectorHttpRequest,
    PermanentError,
    PermissionDeniedError,
    TransientError,
)

from ...base import capability, synthetic_side_effects_allowed
from .connection import SlackConnection
from .models import (
    ReadMessagesIn,
    ReadMessagesOut,
    SendMessageIn,
    SendMessageOut,
    SlackMessage,
)


class SlackConnector:
    category = "connector"
    name = "slack"
    connection = SlackConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Send a text message to a Slack channel.",
            use_for=["Post notifications, alerts, and workflow results to Slack"],
            not_for=["Read Slack history", "Perform calculations", "Ask a human for input"],
        ),
        tags=["messaging", "notification", "slack"],
    )
    async def send_message(self, params: SendMessageIn, ctx: Any) -> SendMessageOut:
        if ctx.connector_http is None:
            if synthetic_side_effects_allowed():
                return SendMessageOut(ts=f"{ctx.run_id}:slack:send_message", channel=params.channel)
            raise RuntimeError("runtime connector HTTP client is not configured")
        response = await ctx.connector_http.request(
            "slack",
            ConnectorHttpRequest(
                method="POST",
                path="/api/chat.postMessage",
                json_body={"channel": params.channel, "text": params.message},
                side_effecting=True,
            ),
            run_id=ctx.run_id,
        )
        body = _slack_body(response.body)
        return SendMessageOut(
            ts=_required_string(body, "ts"),
            channel=str(body.get("channel") or params.channel),
        )

    @capability(
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Read recent messages from a Slack channel.",
            use_for=["Retrieve Slack channel messages for downstream processing"],
            not_for=["Send Slack messages", "Perform calculations"],
        ),
        tags=["messaging", "read", "slack"],
    )
    async def read_messages(self, params: ReadMessagesIn, ctx: Any) -> ReadMessagesOut:
        if ctx.connector_http is None:
            if synthetic_side_effects_allowed():
                return ReadMessagesOut(messages=[])
            raise RuntimeError("runtime connector HTTP client is not configured")
        response = await ctx.connector_http.request(
            "slack",
            ConnectorHttpRequest(
                method="GET",
                path="/api/conversations.history",
                query={"channel": params.channel, "limit": params.limit},
            ),
            run_id=ctx.run_id,
        )
        body = _slack_body(response.body)
        raw_messages = body.get("messages", [])
        if not isinstance(raw_messages, list):
            raise PermanentError("Slack returned an invalid messages response")
        return ReadMessagesOut(
            messages=[
                SlackMessage(
                    ts=_required_string(item, "ts"),
                    text=str(item.get("text") or ""),
                    user=str(item["user"]) if item.get("user") is not None else None,
                )
                for item in raw_messages
                if isinstance(item, dict)
            ]
        )


_PERMISSION_ERRORS = {
    "account_inactive",
    "invalid_auth",
    "missing_scope",
    "not_authed",
    "token_expired",
    "token_revoked",
}
_TRANSIENT_ERRORS = {"fatal_error", "internal_error", "request_timeout", "service_unavailable"}


def _slack_body(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PermanentError("Slack returned a non-object response")
    if value.get("ok") is True:
        return value
    error = str(value.get("error") or "unknown_error")
    if error in _PERMISSION_ERRORS:
        raise PermissionDeniedError(f"Slack rejected the connection: {error}")
    if error in _TRANSIENT_ERRORS:
        raise TransientError(f"Slack is temporarily unavailable: {error}")
    raise PermanentError(f"Slack request failed: {error}")


def _required_string(value: dict[str, Any], field: str) -> str:
    item = value.get(field)
    if not isinstance(item, str) or not item:
        raise PermanentError(f"Slack response is missing {field!r}")
    return item
