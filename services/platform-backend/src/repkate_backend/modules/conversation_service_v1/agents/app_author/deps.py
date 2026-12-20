"""What the app author's model and tools see during one run.

Built from its input by `AppAuthor.run`; the chat's own context never reaches
the author.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..events import TurnStream
from .ports import AppAuthorPorts


@dataclass
class AppAuthorDeps:
    ports: AppAuthorPorts = field(default_factory=AppAuthorPorts)
    #: Who is asking. Every port call is made as them.
    auth: Any = None
    #: What the person said, and the brief used instead when a part is built.
    user_message: str = ""
    prompt_override: str = ""
    #: "general_message" when the caller knows the message is small talk.
    intent_type: str = ""
    app_id: str = ""
    app_summary: dict[str, Any] = field(default_factory=dict)
    pieces: list[dict[str, Any]] = field(default_factory=list)
    #: "" = the app itself, a workflow id = that part.
    focus_ref: str = ""
    focus_moved: bool = False
    plan: dict[str, Any] | None = None
    user_timezone: str = "UTC"
    #: Ask before building each next part, and how many parts one run may build.
    confirm_next_part: bool = True
    max_parts: int = 12
    message_history: list[Any] = field(default_factory=list)
    #: This run's working notes; `AppAuthor.run` turns them into its output.
    agent_outputs: dict[str, Any] = field(default_factory=dict)
    tool_results: dict[str, Any] = field(default_factory=dict)
    stream: TurnStream = field(default_factory=TurnStream)
    #: Trace ids, for logs only.
    conversation_id: str = ""
    message_id: str = ""
