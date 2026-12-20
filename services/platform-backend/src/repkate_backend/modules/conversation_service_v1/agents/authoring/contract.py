"""A document author's contract (the workflow author, the agent author): a
request against a document in; what to say, a card, a question or a save out.
A run is stateless — its paused call comes back as `waiting` in the next input.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..contract import CardAnswer

VERSION = "1"


class AuthorInput(BaseModel):
    #: What to build or change: the person's words, or a part's brief.
    request: str = ""
    #: The document as it stands; {} = a new one.
    document: dict[str, Any] = Field(default_factory=dict)
    workflow_id: str = ""
    #: The draft version an edit is made against.
    version_id: str = ""
    #: The template a new document starts from.
    template_id: str = ""
    #: Its paused apply call, handed back: tool_call_id, operations, and what it
    #: was asked (`description`, else `user_message`); `tool` when not its own.
    waiting: dict[str, Any] | None = None
    #: The person's answer to that call's card.
    answer: CardAnswer | None = None
    #: Earlier turns as model messages, if the caller keeps them.
    history: list[Any] = Field(default_factory=list)
    timezone: str = "UTC"
    #: Ask at most one question at a time.
    one_question_per_turn: bool = False
    #: Logs only.
    trace_id: str = ""
    message_id: str = ""


class AuthorOutput(BaseModel):
    reply: str = ""
    #: A proposed plan: its paused call and what the card shows.
    card_call: dict[str, Any] | None = None
    card_preview: dict[str, Any] | None = None
    #: A structural question, as its items.
    question: list[Any] | None = None
    #: What this run saved: workflow_id, version_id, name.
    saved: dict[str, Any] | None = None
    #: The answered card: tool_call_id, status, operations.
    resolved: dict[str, Any] | None = None
