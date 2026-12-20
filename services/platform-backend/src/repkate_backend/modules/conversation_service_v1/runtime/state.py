"""ConversationState — persisted to Session.pending_action_json between turns.
RUNNING is a concurrency claim set in a locked DB transaction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

#: What `ConversationRepository.claim_chat_turn` decided. "busy" = a turn is already
#: running for this session; "not_found" = no such session for this user.
ClaimAction = Literal["granted", "busy", "not_found"]


class ConversationStatus:
    """Valid states for the conversation state machine."""

    IDLE = "idle"                          # ready to accept and process
    RUNNING = "running"                    # a turn is executing (the claim)
    WAITING_FOR_USER = "waiting_for_user"  # a card or a question is pending


#: Keys inside `accumulated_intent` for what a waiting chat waits on.
_CARD = "pending_plan"
_QUESTION = "pending_compose"


@dataclass
class ConversationState:
    """Persisted state of where the user is in the conversation flow.

    This is a DATABASE RECORD — NOT reconstructed from chat history.
    """

    status: str = ConversationStatus.IDLE

    #: The partial intent a WAITING turn is waiting on (the IntentSummary as last
    #: filled, including its unanswered `clarifications`). Read by IntentAgent to
    #: resume instead of re-classifying from scratch. Cleared once resolved.
    accumulated_intent: dict[str, Any] = field(default_factory=dict)

    #: The last intent that was actually ACTED ON (ready=True), kept after the turn
    #: completes. Without it a successful turn leaves no structured record of what
    #: the system decided the user wanted — recoverable only by re-parsing the raw
    #: LLM transcript, which is precisely the banned "re-interpret chat history"
    #: anti-pattern. Persisted so a retry can re-run the same typed intent instead.
    #: Current-state only (each success overwrites); per-turn history needs the
    #: operation-ledger table, which does not exist yet.
    last_intent: dict[str, Any] = field(default_factory=dict)

    #: An app build's to-do (`agents/app_author/plan.py`), kept between turns
    #: on its own so no card has to carry it. None outside a build.
    plan: dict[str, Any] | None = None

    # ── Persistence ──

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "accumulated_intent": self.accumulated_intent,
            "last_intent": self.last_intent,
            "plan": self.plan,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ConversationState:
        # `.get` throughout: rows written by earlier versions carry extra keys
        # (queue/pending_* fields that no longer exist), which are simply ignored.
        return cls(
            status=data.get("status", ConversationStatus.IDLE),
            accumulated_intent=data.get("accumulated_intent", {}),
            last_intent=data.get("last_intent", {}),
            plan=data.get("plan"),
        )

    # ── Status queries ──

    def is_idle(self) -> bool:
        return self.status == ConversationStatus.IDLE

    def is_running(self) -> bool:
        return self.status == ConversationStatus.RUNNING

    def is_waiting(self) -> bool:
        return self.status == ConversationStatus.WAITING_FOR_USER

    def pending_card(self) -> dict[str, Any] | None:
        """The plan card waiting on the user's answer, if any."""
        card = self.accumulated_intent.get(_CARD)
        return card if isinstance(card, dict) else None

    def pending_question(self) -> dict[str, Any] | None:
        """An app part's author's open question, if any."""
        question = self.accumulated_intent.get(_QUESTION)
        return question if isinstance(question, dict) else None

    # ── Transitions ──

    def set_running(self) -> None:
        self.status = ConversationStatus.RUNNING

    def set_idle(self, *, acted_on: dict[str, Any] | None = None) -> None:
        """Back to ready-for-input. `acted_on` is the resolved intent this turn
        executed — recorded (not cleared) so a later retry can re-run that typed
        intent rather than re-interpreting the conversation.

        Called with no argument by the claim-release path, which must not disturb
        whatever the last real turn recorded.
        """
        self.status = ConversationStatus.IDLE
        self.accumulated_intent = {}
        if acted_on:
            self.last_intent = acted_on

    def set_waiting(self, accumulated: dict[str, Any] | None = None) -> None:
        self.status = ConversationStatus.WAITING_FOR_USER
        if accumulated:
            self.accumulated_intent = accumulated

    def wait_on_card(self, card: dict[str, Any]) -> None:
        self.set_waiting({_CARD: card})

    def wait_on_question(self, question: dict[str, Any]) -> None:
        self.set_waiting({_QUESTION: question})

    def release(self, *, spent: bool = False) -> None:
        """End a turn that never reached its transition (it failed, or the
        browser left): back to whatever the chat was waiting on, still answerable.
        `spent`: the turn already saved the answer it was given (saves follow only
        an approved card), so that card is done and a retry must not apply it twice."""
        if self.is_running():
            if spent:
                self.accumulated_intent = {}
            self.status = (
                ConversationStatus.WAITING_FOR_USER
                if self.accumulated_intent
                else ConversationStatus.IDLE
            )


@dataclass(slots=True)
class ClaimedTurn:
    """Outcome of claiming a session for one chat turn (see
    `ConversationRepository.claim_chat_turn`). Lives here rather than in the
    repository so callers can depend on it without importing the ORM models.

    `state`/`workflow_id`/`origin_template_id`/`agent_history` are only populated
    when granted.
    """

    action: ClaimAction
    state: ConversationState | None = None
    workflow_id: str = ""
    #: The template this session started from, when it has no workflow yet.
    #: Carried for the same reason as `workflow_id`: it names the document the
    #: turn authors against, before one has been saved.
    origin_template_id: str = ""
    #: The session's own `kind` — what it set out to author. Only meaningful
    #: while `workflow_id` is empty; see `_resolve_kind`.
    kind: str = ""
    #: The session's scope ("app" routes to the app author and skips the kind
    #: classifier). Carried so the turn never re-reads the row to learn it.
    scope: str = ""
    #: The app an `app`-scoped session authors, or the app a `workflow`-scoped
    #: session BELONGS to (its saved workflow attaches back to that app).
    app_id: str = ""
    #: What the conversation is looking at: "" = the app itself, a workflow id
    #: = that piece. Written back by any turn that moves it, so resume reopens
    #: where the user was.
    focus_ref: str = ""
    agent_history: list[Any] | None = None

    @property
    def granted(self) -> bool:
        return self.state is not None
