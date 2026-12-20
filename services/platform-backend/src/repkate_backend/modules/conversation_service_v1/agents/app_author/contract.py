"""The app author's contract: everything one run takes, and everything it gives
back. No chat, session or intent agent is needed to use it.

A run is stateless. What must outlive it (the build's to-do, the card or
question left waiting) comes back in the output; the caller stores it and hands
it back in the next input.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..contract import CardAnswer

VERSION = "1"


class AppAuthorInput(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    #: What the person said.
    request: str = ""
    #: The app as it stands (id, name, description, status, spec); {} = none yet.
    app: dict[str, Any] = Field(default_factory=dict)
    #: Its parts as they stand: id, name, description, status.
    pieces: list[dict[str, Any]] = Field(default_factory=list)
    #: "" = the app itself, a workflow id = that part.
    focus: str = ""
    #: The build's to-do so far (`plan.py`).
    plan: dict[str, Any] | None = None
    #: The card or question this author left last run, handed back unchanged.
    waiting: dict[str, Any] | None = None
    #: The person's answer to that card.
    answer: CardAnswer | None = None
    #: "Continue building" was pressed. Chats from before the plan existed send
    #: their checklist's parts here.
    continue_build: dict[str, Any] | None = None
    #: Earlier turns as model messages, if the caller keeps them.
    history: list[Any] = Field(default_factory=list)
    #: True when the caller already knows the message is small talk.
    small_talk: bool = False
    timezone: str = "UTC"
    #: Ask before building each next part of a plan, and how many one run may build.
    confirm_next_part: bool = True
    max_parts: int = 12
    #: Logs only.
    trace_id: str = ""
    message_id: str = ""


class AppAuthorOutput(BaseModel):
    reply: str = ""
    #: A card to show: its paused call and what it shows (changes, missing, target).
    card_call: dict[str, Any] | None = None
    card_preview: dict[str, Any] | None = None
    #: A question to show, as its items.
    question: list[Any] | None = None
    #: Hand back as `waiting` next run; "card" or "question" says which.
    waiting: dict[str, Any] | None = None
    waiting_for: str | None = None
    #: The build's to-do after this run.
    plan: dict[str, Any] | None = None
    #: What this run saved: workflow_id, version_id, name.
    saved: dict[str, Any] | None = None
    #: The part this run attached to the app, by its plan name.
    built_part: str = ""
    #: The part whose card or question is out now.
    building_part: str = ""
    #: The app this run created: id, name.
    created_app: dict[str, Any] | None = None
    #: Where the conversation now looks, when this run moved it.
    focus: str | None = None
    #: The answered card: tool_call_id, status, operations.
    resolved: dict[str, Any] | None = None
