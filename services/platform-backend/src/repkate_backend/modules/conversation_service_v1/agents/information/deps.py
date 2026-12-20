"""What the information agent's model and tools see during one run."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..events import TurnStream

if TYPE_CHECKING:
    from ..ports import CapabilityPort, ExecutionPort, WorkflowPort


@dataclass(slots=True)
class InformationPorts:
    #: Saved workflows, to list and read.
    workflow: WorkflowPort | None = None
    #: The capability catalog: which providers and actions exist.
    capability: CapabilityPort | None = None
    #: Workflow runs; None when this caller cannot read them.
    execution: ExecutionPort | None = None


@dataclass
class InformationDeps:
    ports: InformationPorts = field(default_factory=InformationPorts)
    #: Who is asking. Every port call is made as them.
    auth: Any = None
    intent: dict[str, Any] = field(default_factory=dict)
    user_message: str = ""
    prompt_override: str = ""
    message_history: list[Any] = field(default_factory=list)
    agent_outputs: dict[str, Any] = field(default_factory=dict)
    stream: TurnStream = field(default_factory=TurnStream)
    #: Logs only.
    conversation_id: str = ""
    intent_type: str = "information"
