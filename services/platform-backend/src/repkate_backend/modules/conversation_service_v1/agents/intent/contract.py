"""The intent agent's contract: a message in, what kind of request it is out.
It routes; it never answers a request itself (small talk aside)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

VERSION = "1"


class IntentInput(BaseModel):
    #: What the person said.
    request: str = ""
    #: Facts about where the message was said (the app, the workflow, the
    #: timezone), stated so they are never asked.
    facts: str = ""
    #: Data a tapped suggestion carried, already answered.
    suggestion: dict[str, Any] = Field(default_factory=dict)
    #: Earlier turns as model messages, if the caller keeps them.
    history: list[Any] = Field(default_factory=list)
    #: Logs only.
    trace_id: str = ""


class IntentOutput(BaseModel):
    #: "workflow_authoring", "execution", "information" or "general_message".
    intent_type: str = ""
    #: The intent's fields as the schema declares them.
    fields: dict[str, Any] = Field(default_factory=dict)
    #: The answer to small talk, when that is what it was.
    reply: str = ""
