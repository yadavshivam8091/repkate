"""Gmail capability declarations."""

from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel, Field
from repkate_contracts import CapabilityIntent

from ...base import action, synthetic_side_effects_allowed
from .connection import GmailConnection


class ComposeIn(BaseModel):
    to: list[str] = Field(min_length=1)
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)
    cc: list[str] = Field(default_factory=list)
    bcc: list[str] = Field(default_factory=list)


class ComposeOut(BaseModel):
    draft_id: str
    thread_id: str | None = None


class ReadIn(BaseModel):
    query: str = ""
    limit: int = Field(default=20, ge=1, le=100)


class EmailSummary(BaseModel):
    id: str
    subject: str | None = None
    from_email: str | None = None
    snippet: str | None = None


class ReadOut(BaseModel):
    messages: list[EmailSummary] = Field(default_factory=list)


class DeleteIn(BaseModel):
    message_id: str = Field(min_length=1)


class DeleteOut(BaseModel):
    deleted: bool
    message_id: str


class GmailConnector:
    category = "connector"
    name = "gmail"
    connection = GmailConnection()
    runner = "mcp"

    # No real Gmail adapter yet. FAIL CLOSED in http/prod (a run must never claim
    # an email was sent/deleted when it wasn't). Synthetic log-and-succeed only
    # under the in-memory smoke harness or the explicit ALLOW_SYNTHETIC_SIDE_EFFECTS
    # dev opt-in.
    @action(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create an email draft in Gmail.",
            use_for=["Prepare an email for later review or sending"],
            not_for=["Read email", "Delete email", "Perform calculations"],
        ),
        tags=["email", "gmail", "draft"],
    )
    async def compose(self, params: ComposeIn, ctx: Any) -> ComposeOut:
        if not synthetic_side_effects_allowed():
            raise NotImplementedError(
                "gmail.compose has no real adapter configured. Set "
                "ALLOW_SYNTHETIC_SIDE_EFFECTS=true (dev only) to log-and-succeed."
            )
        mode = os.getenv("BACKEND_CLIENT", "http")
        print(f"[gmail:{mode}:synthetic] to={params.to} subject={params.subject!r}", flush=True)
        return ComposeOut(draft_id=f"{ctx.run_id}:gmail:compose", thread_id=None)

    @action(
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Search and read email summaries from Gmail.",
            use_for=["Retrieve emails matching a Gmail search query"],
            not_for=["Compose or send email", "Delete email", "Perform calculations"],
        ),
        tags=["email", "gmail", "read", "search"],
    )
    async def read(self, params: ReadIn, ctx: Any) -> ReadOut:
        if not synthetic_side_effects_allowed():
            raise NotImplementedError("gmail.read has no real adapter configured.")
        return ReadOut(messages=[])

    @action(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Delete a Gmail message by its identifier.",
            use_for=["Remove a specific email after explicit workflow selection"],
            not_for=["Read email", "Compose email", "Transform data"],
        ),
        tags=["email", "gmail", "delete"],
    )
    async def delete(self, params: DeleteIn, ctx: Any) -> DeleteOut:
        if not synthetic_side_effects_allowed():
            raise NotImplementedError(
                "gmail.delete has no real adapter configured. Set "
                "ALLOW_SYNTHETIC_SIDE_EFFECTS=true (dev only) to log-and-succeed."
            )
        mode = os.getenv("BACKEND_CLIENT", "http")
        print(f"[gmail:{mode}:synthetic] delete {params.message_id}", flush=True)
        return DeleteOut(deleted=True, message_id=params.message_id)
