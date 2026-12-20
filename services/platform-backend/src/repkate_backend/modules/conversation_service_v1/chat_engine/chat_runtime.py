"""ChatRuntime — runs one chat turn end to end: claim the session, let the router
pick the turn's handler, stream its events through the web channel, then
persist the turn and release the claim."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

import anyio
from ag_ui.core import BaseEvent, RunAgentInput

from repkate_backend.core.logging import get_logger

from ..agents.events import TURN_FAILED_MESSAGE
from ..exceptions import SessionNotFoundError, TurnAlreadyRunningError
from ..subjects import resolve as resolve_subject
from . import turns
from .agui_stream import ChatStream
from .outcome import record_turn
from .router import Turn, route

if TYPE_CHECKING:
    from collections.abc import Callable

    from repkate_backend.modules.user_service.dependencies import AuthClaims

    from ..agents.contract import TargetAgent
    from ..runtime.context import AgentContext
    from ..runtime.state import ConversationState
    from ..services.conversation_service import ConversationService
    from .orchestrator import Orchestrator

log = get_logger(__name__)


async def _turn_events(
    context: AgentContext,
    state: ConversationState,
    intent_agent: TargetAgent,
    orchestrator: Orchestrator,
) -> AsyncIterator[Any]:
    """The whole turn as ONE event stream: the handler the router picks, then
    the turn's history entry.

    A failing leg raises straight out of here — later legs never run, history
    and session state stay as they were, and the channel turns the raise into
    its terminal error. That's why there is no error handling in this function.
    """
    turn = Turn(context, state, intent_agent, orchestrator, turns.runner_for(context.subject))
    async for event in route(turn):
        yield event
    record_turn(context)


def run_chat_turn(
    run_input: RunAgentInput,
    context: AgentContext,
    state: ConversationState,
    intent_agent: TargetAgent,
    orchestrator: Orchestrator,
) -> AsyncIterator[BaseEvent]:
    """The agent legs of one turn as AG-UI events. One `transform_stream` call for
    the whole turn, so the adapter owns the boundary and the error semantics."""
    stream = ChatStream(run_input=run_input)
    return stream.transform_stream(
        _turn_events(context, state, intent_agent, orchestrator)
    )


class ChatRuntime:
    """Runs one chat turn end to end. A channel calls `run_turn` with its own
    encoder (the web's is `handle_chat`) and streams what it yields — no turn
    logic above this class, and none below it in the agents."""

    def __init__(
        self,
        service: ConversationService,
        intent_agent: TargetAgent,
        orchestrator: Orchestrator,
    ) -> None:
        self._service = service
        self._intent_agent = intent_agent
        self._orchestrator = orchestrator

    def handle_chat(
        self,
        session_id: str,
        current_user: AuthClaims,
        text: str,
        run_input: RunAgentInput,
        *,
        scope: str,
    ) -> AsyncIterator[BaseEvent]:
        """The web channel's turn: `run_turn`, encoded as AG-UI."""
        return self.run_turn(
            session_id, current_user, text,
            metadata=run_input.forwarded_props,
            scope=scope,
            encode=ChatStream(run_input=run_input).transform_stream,
        )

    async def run_turn(
        self,
        session_id: str,
        current_user: AuthClaims,
        text: str,
        *,
        metadata: dict[str, Any] | None,
        scope: str,
        encode: Callable[[AsyncIterator[Any]], AsyncIterator[Any]],
    ) -> AsyncIterator[Any]:
        """Claim the session, stream the turn through the channel's `encode`, then
        persist and release the claim.

        `scope` is the route's: a session posted to the other scope's route is a
        `SessionNotFoundError` (404) BEFORE anything is claimed or persisted.
        Raises `TurnAlreadyRunningError` (409) if a turn is already running for this
        session — the claim is taken before any streaming starts, so this is a plain
        error response, not a half-open stream.
        """
        session = await self._service.get_session(
            current_user.user_id, current_user.account_id, session_id,
        )
        if turns.runner_for(resolve_subject(session.scope)) is not turns.RUNNERS[scope]:
            raise SessionNotFoundError(
                f"Conversation session '{session_id}' is not a {scope} conversation"
            )
        claim, context = await self._service.claim_turn(
            session_id, current_user, text, metadata=metadata,
        )
        if context is None or claim.state is None:
            log.info("chat_turn_not_claimed", session_id=session_id, action=claim.action)
            raise TurnAlreadyRunningError

        state = claim.state
        error: str | None = None

        async def turn() -> AsyncIterator[Any]:
            nonlocal error
            try:
                async for event in _turn_events(
                    context, state, self._intent_agent, self._orchestrator,
                ):
                    yield event
            except Exception:
                # The channel shows its own error; the persisted reply says the same.
                error = TURN_FAILED_MESSAGE
                raise

        try:
            async for event in encode(turn()):
                yield event
        finally:
            # Always release the claim, including on client disconnect (the generator
            # is closed mid-stream and the loop above never finishes). Without this
            # the session stays RUNNING and rejects every later message forever.
            state.plan = context.plan
            state.release(spent="saved_workflow" in context.agent_outputs)
            # Shielded: on disconnect Starlette cancels the response task, and an
            # unshielded await here would be cancelled too, leaving RUNNING forever.
            with anyio.CancelScope(shield=True):
                await self._service.complete_turn_from_context(
                    session_id, context, state, error=error,
                )
