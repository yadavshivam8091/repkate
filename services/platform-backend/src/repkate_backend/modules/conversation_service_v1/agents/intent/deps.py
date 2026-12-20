"""What the intent agent's model sees during one run."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..events import TurnStream


@dataclass
class IntentDeps:
    facts: str = ""
    user_message: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    prompt_override: str = ""
    message_history: list[Any] = field(default_factory=list)
    stream: TurnStream = field(default_factory=TurnStream)
    #: Filled by the run.
    intent_type: str = ""
    intent_summary: dict[str, Any] = field(default_factory=dict)
    agent_outputs: dict[str, Any] = field(default_factory=dict)
    #: Logs only.
    conversation_id: str = ""
