"""Google Docs native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest

from ...base import capability
from .._http import request_object, required_string
from .connection import GoogleDocsConnection
from .models import CreateDocumentIn, CreateDocumentOut


class GoogleDocsConnector:
    category = "connector"
    name = "google_docs"
    connection = GoogleDocsConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create an empty Google document.",
            use_for=["Create a document to hold a generated workflow report"],
            not_for=["Append report content", "Upload a binary file"],
        ),
        tags=["google", "docs", "document", "report"],
    )
    async def create_document(self, params: CreateDocumentIn, ctx: Any) -> CreateDocumentOut:
        value = await request_object(
            ctx,
            "google_docs",
            ConnectorHttpRequest(
                method="POST",
                path="/documents",
                json_body={"title": params.title},
                side_effecting=True,
            ),
        )
        return CreateDocumentOut(
            document_id=required_string("google_docs", value, "documentId"),
            title=str(value.get("title") or params.title),
        )
