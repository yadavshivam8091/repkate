"""Per-scope turn runners — HOW a turn of each kind of conversation runs.

`subjects/` says what a conversation is ABOUT and bundles the leaf-level
differences (facts, routes, the post-save hook). The turn-level differences —
how a card resumes, which pending shapes persist between turns, whether a saved
piece starts the next one — need the chat engine itself (`legs`, `outcome`,
the turn events), which that leaf must never import. They live here instead,
one module per scope, so the router's handlers never ask which scope they are
running — no plan-shape or compose-marker branches there.

Resolved ONCE per turn, from the subject the context already carries — the
same rule as the subject itself: no second lookup deeper down.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any, Protocol

from ..adapters import app_author as app_turns
from ..adapters import workflow_author as workflow_turns

if TYPE_CHECKING:
    from ...runtime.context import AgentContext
    from ...runtime.state import ConversationState
    from ...subjects import SessionSubject
    from ..orchestrator import Orchestrator


class TurnRunner(Protocol):
    """What a scope's turn module provides. Module-level functions, no state."""

    def resume(
        self,
        context: AgentContext,
        state: ConversationState,
        orchestrator: Orchestrator,
        pending: dict[str, Any],
        response: dict[str, Any],
    ) -> AsyncIterator[Any]:
        """The turn that answers a pending card."""
        ...

    def intercept(
        self, context: AgentContext, state: ConversationState, orchestrator: Orchestrator,
    ) -> AsyncIterator[Any] | None:
        """A turn this scope handles BEFORE the intent leg (an answer to an open
        question of its own), or None to run the message as a normal turn."""
        ...

    def transition(self, state: ConversationState, context: AgentContext) -> None:
        """Persist where the turn left the conversation."""
        ...


RUNNERS: dict[str, TurnRunner] = {
    "app": app_turns,
    "workflow": workflow_turns,
}


def runner_for(subject: SessionSubject) -> TurnRunner:
    """The runner for a session's subject. Scopes without one of their own
    (control_plane, assistant) run as workflow turns — the rail they always
    were on."""
    return RUNNERS.get(subject.scope, workflow_turns)


__all__ = ["RUNNERS", "TurnRunner", "runner_for"]
