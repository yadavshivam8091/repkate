"""AgentContext — shared context passed between all agents in the pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from pydantic_ai.messages import ModelMessage

from ..agents.events import TurnStream
from ..subjects import SessionSubject, resolve

if TYPE_CHECKING:
    from repkate_backend.modules.user_service.dependencies import AuthClaims

    from ..agents.ports import CapabilityPort, WorkflowPort


@dataclass(slots=True)
class ToolPorts:
    """Ports tools call through for one turn."""

    capability: CapabilityPort
    workflow: WorkflowPort
    #: The raw CapabilityCatalogService — the operations pipeline
    #: (`run_workflow_operations`) validates against it directly.
    catalog: Any = None
    #: The WorkflowAppService, for app-scoped turns only — how an approved
    #: piece is attached INTO the app (section row, design worker, activity)
    #: through the exact machinery the app-create flow uses. None elsewhere.
    apps: Any = None


@dataclass
class AgentContext:
    """What the chat knows about one turn. Agents never see it: each adapter
    maps it to its agent's input, and the agent's output back onto it."""

    # Identity
    auth: AuthClaims | None = None
    conversation_id: str = ""
    message_id: str = ""
    workflow_id: str = ""
    # The user's raw message
    user_message: str = ""
    # What the routed agent is actually prompted with when it differs from the
    # message: a composed piece's author, resumed with its own brief plus the
    # user's answer to the question it asked. Empty = the message itself.
    prompt_override: str = ""

    # What this turn is authoring: "workflow" (ordinary, step-by-step) or
    # "agent_workflow". Resolved once at claim time by `_resolve_kind` — read it,
    # never re-derive it from the document or the user's wording.
    kind: str = "workflow"

    # The session's scope. Behavior never branches on it directly — the
    # SUBJECT below is its resolved form, and everything dispatches through that.
    scope: str = ""

    # WHAT this conversation authors — the per-scope behavior bundle (see
    # `subjects/`). Resolved from `scope` exactly once, when the context is
    # built at claim time, and passed inward with it; nothing downstream ever
    # re-asks `scope`.
    subject: SessionSubject = field(init=False)

    # The app an `app`-scoped session authors, and what the conversation is
    # looking at ("" = the app itself, a workflow id = that piece). Both read
    # off the session row at claim time, like `workflow_id`.
    app_id: str = ""
    focus_ref: str = ""
    # Set by anything that moves the focus this turn (the `set_focus` tool, a
    # freshly authored piece) — the flag that makes the move persist.
    focus_moved: bool = False

    # App-scope facts, read FRESH from the DB at claim time — never remembered
    # from history. `app_summary` is a receipt (id/name/description/status),
    # `pieces` the index of the app's workflows (id, name, one line, status).
    # Full workflow documents never ride the context for an app session.
    app_summary: dict[str, Any] = field(default_factory=dict)
    pieces: list[dict[str, Any]] = field(default_factory=list)

    # The workflow document this session is bound to, as stored (draft-else-active),
    # loaded once per turn by ConversationService.claim_turn. `{}` when the session
    # has no workflow yet (a create). Injected straight into the authoring agent's
    # prompt — deliberately NOT fetched via a tool call.
    workflow_json: dict[str, Any] = field(default_factory=dict)

    # The stored draft's version id, captured with `workflow_json` at claim time.
    # The operations pipeline requires it as `base_version_id` on an edit.
    draft_version_id: str = ""

    # The curated template this session was opened from, if any. With `workflow_id`
    # still empty it means `workflow_json` above IS that template — the difference
    # between "fill this in" and "change what's saved", which is a fact about the
    # session and never something to re-derive from the user's wording.
    origin_template_id: str = ""

    # The IANA zone the user is in RIGHT NOW, sent by their browser with the turn
    # (`Intl.DateTimeFormat().resolvedOptions().timeZone`). Where they are beats
    # what a profile field says they once chose, and either way it is a fact we
    # hold — so a schedule never has to ask for it.
    user_timezone: str = "UTC"


    # Intent (filled by IntentAgent, read by Orchestrator + downstream agents)
    intent_type: str = ""

    intent_summary: dict[str, Any] = field(default_factory=dict)

    # The app build's to-do for this turn, from the chat state; saved back when
    # the turn ends, whether or not it succeeded, since its statuses record saves.
    plan: dict[str, Any] | None = None

    # Agent outputs (each agent writes its result here)
    agent_outputs: dict[str, Any] = field(default_factory=dict)

    # Client-supplied metadata for this turn, echoed back from the suggestion chip
    # the user tapped. `{}` for a typed message.
    metadata: dict[str, Any] = field(default_factory=dict)

    # Ports the tools call through this turn (built by ConversationService.claim_turn)
    ports: ToolPorts | None = None

    # Outbound channel for progress reported from inside a leg (see TurnStream).
    stream: TurnStream = field(default_factory=TurnStream)

    # Pydantic-ai message history, threaded across agent legs within this turn and
    # persisted to Session.agent_history_json between turns.
    message_history: list[ModelMessage] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.subject = resolve(self.scope)
