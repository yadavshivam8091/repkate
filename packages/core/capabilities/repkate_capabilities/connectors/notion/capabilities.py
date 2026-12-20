"""Notion native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .._http import request_object, required_string
from .connection import NotionConnection
from .models import CreatePageIn, CreatePageOut


class NotionConnector:
    category = "connector"
    name = "notion"
    connection = NotionConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create a page under a Notion parent page.",
            use_for=["Create a workflow report, checklist, or case record in Notion"],
            not_for=["Append blocks to an existing page", "Search Notion"],
        ),
        tags=["notion", "workspace", "page", "report"],
    )
    async def create_page(self, params: CreatePageIn, ctx: Any) -> CreatePageOut:
        value = await request_object(
            ctx,
            "notion",
            ConnectorHttpRequest(
                method="POST",
                path="/pages",
                headers={"Notion-Version": "2022-06-28"},
                json_body={
                    "parent": {"type": "page_id", "page_id": params.parent_page_id},
                    "properties": {
                        params.title_property_name: {
                            "title": [{"type": "text", "text": {"content": params.title}}]
                        }
                    },
                },
                side_effecting=True,
            ),
        )
        return CreatePageOut(
            page_id=required_string("notion", value, "id"),
            url=value.get("url") if isinstance(value.get("url"), str) else None,
        )
