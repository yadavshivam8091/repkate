"""Which handler takes a turn, and the handlers themselves.

First match wins:

1. card answer    — the message answers the pending plan card; the scope resumes it.
2. scope turn     — the scope's own open question or command (an app part's author).
3. template setup — a template was picked: its card is built by code, no model.
4. classified     — the intent agent reads the message, then the job it names runs:
                    small talk, run or publish, or an agent (ask, author, build an app).

A new kind of turn is one more handler in `HANDLERS`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from repkate_backend.core.logging import get_logger

from ..agents.events import ROUTE_STEP, ProgressStatus, ProgressStep, Say, open_panel, progress
from ..agents.leg import drained_progress
from .adapters import intent as intent_adapter
from .outcome import EXECUTION_INTENT_TYPE, offer_execution, pause_events
from .template_setup import template_setup_events, template_setup_id

if TYPE_CHECKING:
    from ..agents.contract import TargetAgent
    from ..runtime.context import AgentContext
    from ..runtime.state import ConversationState
    from .orchestrator import Orchestrator
    from .turns import TurnRunner

log = get_logger(__name__)


@dataclass(slots=True)
class Turn:
    """Everything a handler needs, gathered once per turn."""

    context: AgentContext
    state: ConversationState
    intent_agent: TargetAgent
    orchestrator: Orchestrator
    #: The session scope's turn behavior (see `turns/`).
    runner: TurnRunner


#: Takes the turn by returning its events, or passes with None.
Handler = Callable[[Turn], AsyncIterator[Any] | None]


def route(turn: Turn) -> AsyncIterator[Any]:
    """The events of the first handler that takes this turn."""
    for handler in HANDLERS:
        if (events := handler(turn)) is not None:
            return events
    raise AssertionError("`classified` takes every turn")


# ── The handlers ──


def _resume_request(
    context: AgentContext, state: ConversationState,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(pending_plan, card_response) when THIS turn answers the pending card.

    The frontend answers a card via `forwardedProps.card_response`
    ({tool_call_id, approved, operations?, reason?}), with the card's answers
    already folded into `operations`. A response whose call id doesn't match
    what's actually pending is stale (superseded card, second device) and is
    ignored — the message then runs as a normal turn.
    """
    pending = state.pending_card()
    response = context.metadata.get("card_response")
    if pending is None or not isinstance(response, dict):
        return None
    if response.get("tool_call_id") != pending.get("tool_call_id"):
        log.info("card_response_stale", conversation_id=context.conversation_id)
        return None
    return pending, response


def card_answer(turn: Turn) -> AsyncIterator[Any] | None:
    if resume := _resume_request(turn.context, turn.state):
        pending, response = resume
        return turn.runner.resume(turn.context, turn.state, turn.orchestrator, pending, response)
    return None


def scope_turn(turn: Turn) -> AsyncIterator[Any] | None:
    return turn.runner.intercept(turn.context, turn.state, turn.orchestrator)


def template_setup(turn: Turn) -> AsyncIterator[Any] | None:
    return _template_setup(turn) if template_setup_id(turn.context) else None


async def _template_setup(turn: Turn) -> AsyncIterator[Any]:
    # Picking a template is not a message to classify — the blanks are
    # statically known, so the plan card is built by code, no model.
    async for event in template_setup_events(turn.context):
        yield event
    for event in pause_events(turn.context):
        yield event
    turn.runner.transition(turn.state, turn.context)


def classified(turn: Turn) -> AsyncIterator[Any]:
    return _classified(turn)


async def _classified(turn: Turn) -> AsyncIterator[Any]:
    context = turn.context
    yield progress(ProgressStep.UNDERSTANDING_REQUEST, ProgressStatus.ACTIVE)
    async for event in intent_adapter.classify(context, turn.intent_agent):
        yield event
    # The intent leg never blocks (`IntentAgent.apply_result`): every turn routes.
    yield progress(ProgressStep.UNDERSTANDING_REQUEST, ProgressStatus.DONE)
    async for event in _job_for(context)(turn):
        yield event
    turn.runner.transition(turn.state, context)


HANDLERS: tuple[Handler, ...] = (card_answer, scope_turn, template_setup, classified)


# ── The jobs a classified turn runs ──


def _is_general(context: AgentContext) -> bool:
    """Chit-chat — GeneralMessageIntent carries the answer, so there is no target
    agent to route to and nothing left pending. Unless the session's subject
    says otherwise: an app session routes it to the app author, and then it is
    an ordinary routed turn."""
    return (
        context.intent_type == "general_message"
        and context.subject.agent_for(context.intent_type, context.kind) is None
    )


def _job_for(context: AgentContext) -> Callable[[Turn], AsyncIterator[Any]]:
    if _is_general(context):
        return small_talk
    if context.intent_type == EXECUTION_INTENT_TYPE:
        return run_or_publish
    return agent_job


async def small_talk(turn: Turn) -> AsyncIterator[Any]:
    """The intent carries the answer. Starter prompts and templates ride the
    frontend's welcome block, so no suggestion chips are sent."""
    if reply := (turn.context.agent_outputs.get("result") or {}).get("text"):
        yield Say(str(reply))


async def run_or_publish(turn: Turn) -> AsyncIterator[Any]:
    """No agent: the card is the whole turn, and the frontend performs the action."""
    context = turn.context
    yield progress(ProgressStep.RUNNING_WORKFLOW, ProgressStatus.ACTIVE)
    yield progress(ProgressStep.RUNNING_WORKFLOW, ProgressStatus.DONE)
    if offer := offer_execution(context):
        yield offer
    # Nothing to offer: `offer_execution` left the reason as the reply.
    elif text := (context.agent_outputs.get("result") or {}).get("text"):
        yield Say(str(text))


async def agent_job(turn: Turn) -> AsyncIterator[Any]:
    """The agent the session's subject names for this intent, then what it left:
    a card or a question, the panel for a saved draft, the offer to publish it."""
    context = turn.context
    step = ROUTE_STEP.get(context.intent_type)
    if step is not None:
        yield progress(step, ProgressStatus.ACTIVE)
    async for event in turn.orchestrator.run(context, turn.state):
        yield event
    # The deterministic authoring path never enters `stream_agent_leg`, so its
    # validating/saving stages are still buffered — drain them here.
    for marker in drained_progress(context):
        yield marker
    if step is not None:
        yield progress(step, ProgressStatus.DONE)
    if turn.orchestrator.owns_outcome(context):
        return
    for event in pause_events(context):
        yield event
    # A saved draft is shown, not inferred from progress the frontend has
    # already cleared; then the subject's post-save hook runs.
    if saved := context.agent_outputs.get("saved_workflow"):
        yield open_panel(saved["workflow_id"], saved.get("version_id"))
        if bridged := await context.subject.on_saved(context):
            yield bridged
    if context.subject.offers_publish_on_save and (offer := offer_execution(context)):
        yield offer
