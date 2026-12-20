"""What a document author's model and tools see during one run."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..events import TurnStream

if TYPE_CHECKING:
    from ..ports import CapabilityPort, WorkflowPort


@dataclass(slots=True)
class AuthorPorts:
    #: The capability catalog as the model searches it.
    capability: CapabilityPort | None = None
    #: Saved workflow documents and templates.
    workflow: WorkflowPort | None = None
    #: The capability catalog, for validating a document.
    catalog: Any = None


@dataclass
class AuthorDeps:
    ports: AuthorPorts = field(default_factory=AuthorPorts)
    #: Who is asking. Every port call is made as them.
    auth: Any = None
    user_message: str = ""
    prompt_override: str = ""
    workflow_id: str = ""
    draft_version_id: str = ""
    origin_template_id: str = ""
    workflow_json: dict[str, Any] = field(default_factory=dict)
    user_timezone: str = "UTC"
    one_question_per_turn: bool = False
    #: True while its paused call is being resumed with an answer.
    resuming: bool = False
    message_history: list[Any] = field(default_factory=list)
    agent_outputs: dict[str, Any] = field(default_factory=dict)
    stream: TurnStream = field(default_factory=TurnStream)
    intent_type: str = "workflow_authoring"
    #: Logs only.
    conversation_id: str = ""
    message_id: str = ""
