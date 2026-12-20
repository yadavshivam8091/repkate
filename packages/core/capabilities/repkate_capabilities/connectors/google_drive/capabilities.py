"""Google Drive native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .._http import request_object, required_string
from .connection import GoogleDriveConnection
from .models import CreateFolderIn, CreateFolderOut


class GoogleDriveConnector:
    category = "connector"
    name = "google_drive"
    connection = GoogleDriveConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create a folder in Google Drive.",
            use_for=["Create a destination folder for workflow artifacts"],
            not_for=["Upload a file", "Read file contents"],
        ),
        tags=["google", "drive", "storage", "folder"],
    )
    async def create_folder(self, params: CreateFolderIn, ctx: Any) -> CreateFolderOut:
        body: dict[str, Any] = {
            "name": params.name,
            "mimeType": "application/vnd.google-apps.folder",
        }
        if params.parent_folder_id:
            body["parents"] = [params.parent_folder_id]
        value = await request_object(
            ctx,
            "google_drive",
            ConnectorHttpRequest(
                method="POST",
                path="/files",
                query={"fields": "id,name,webViewLink"},
                json_body=body,
                side_effecting=True,
            ),
        )
        return CreateFolderOut(
            folder_id=required_string("google_drive", value, "id"),
            name=str(value.get("name") or params.name),
            web_view_link=value.get("webViewLink")
            if isinstance(value.get("webViewLink"), str)
            else None,
        )
