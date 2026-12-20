"""Conversation service contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from repkate_backend.modules.conversation_service_v1.models import (
    MessageRole,
    MessageSourceKind,
    SessionScope,
    SessionStatus,
)


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: SessionScope
    title: str | None = Field(default=None, max_length=200)
    origin_template_id: str | None = None
    #: Required in spirit for scope=app (the session is that app's conversation).
    #: Legal on scope=workflow too: the session then BELONGS to that app, and the
    #: workflow it saves is attached back to the app. Ignored by other scopes.
    app_id: str | None = None


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    scope: SessionScope
    status: SessionStatus
    title: str
    workflow_id: str | None
    origin_template_id: str | None
    app_id: str | None = None
    #: Where the conversation was looking (null = the app) — lets the client
    #: reopen an app session exactly where the user left it.
    focus_ref: str | None = None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    id: str
    role: MessageRole
    created_at: str
    parts: list[dict[str, Any]]
    source_kind: MessageSourceKind = MessageSourceKind.chat
    status: str = "complete"
    stop_reason: str | None = None
    optimistic_id: str | None = None
    gen_id: int | None = None
