"""Microsoft Teams native Microsoft Graph capabilities."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .._http import request_object, required_string
from .connection import MicrosoftTeamsConnection
from .models import SendChannelMessageIn, SendChannelMessageOut


class MicrosoftTeamsConnector:
    category = "connector"
    name = "microsoft_teams"
    connection = MicrosoftTeamsConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Post an HTML message to a Microsoft Teams channel.",
            use_for=["Notify an operations or hiring channel about workflow progress"],
            not_for=["Create a Teams channel", "Read Teams messages"],
        ),
        tags=["microsoft", "teams", "messaging", "notification"],
    )
    async def send_channel_message(
        self, params: SendChannelMessageIn, ctx: Any
    ) -> SendChannelMessageOut:
        value = await request_object(
            ctx,
            "microsoft_teams",
            ConnectorHttpRequest(
                method="POST",
                path=(
                    f"/teams/{quote(params.team_id, safe='')}/channels/"
                    f"{quote(params.channel_id, safe='')}/messages"
                ),
                json_body={"body": {"contentType": "html", "content": params.content}},
                side_effecting=True,
            ),
        )
        return SendChannelMessageOut(
            message_id=required_string("microsoft_teams", value, "id"),
            created_at=value.get("createdDateTime")
            if isinstance(value.get("createdDateTime"), str)
            else None,
        )
