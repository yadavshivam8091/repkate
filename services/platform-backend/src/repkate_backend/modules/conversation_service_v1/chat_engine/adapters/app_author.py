"""The app chat's adapter for the app author.

The chat's state becomes the author's input; its output becomes the chat's
again: the message's parts, the session's app and focus, the build's to-do, and
what is left waiting. The author itself never sees any of it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from repkate_backend.core.config import get_settings

from ...agents.app_author.contract import AppAuthorInput, AppAuthorOutput, CardAnswer
from ...agents.app_author.ports import AppAuthorPorts
from ...agents.app_author.run import AppAuthor
from .. import outcome
from .pieces import ChatPieceBuilder, ChatTemplates

if TYPE_CHECKING:
    from ...runtime.context import AgentContext
    from ...runtime.state import ConversationState
    from ..orchestrator import Orchestrator

AGENT = "app_authoring"
#: The author shows its own cards and questions.
OWNS_OUTCOME = True
#: Where one turn's output waits for `transition`.
_WAITING = "app_author_waiting"


def _input(context: AgentContext, **extra: Any) -> AppAuthorInput:
    settings = get_settings()
    return AppAuthorInput(
        request=context.user_message,
        app=dict(context.app_summary),
        pieces=list(context.pieces),
        focus=context.focus_ref,
        plan=context.plan,
        history=list(context.message_history),
        small_talk=context.intent_type == "general_message",
        timezone=context.user_timezone,
        confirm_next_part=settings.conversation_confirm_next_part,
        max_parts=settings.conversation_max_build_parts,
        trace_id=context.conversation_id,
        message_id=context.message_id,
        **extra,
    )


def _ports(context: AgentContext, orchestrator: Orchestrator) -> AppAuthorPorts:
    ports = context.ports
    return AppAuthorPorts(
        apps=ports.apps if ports else None,
        workflow=ports.workflow if ports else None,
        catalog=ports.catalog if ports else None,
        pieces=ChatPieceBuilder(orchestrator, context),
        templates=ChatTemplates(context),
    )


async def _run(
    context: AgentContext,
    state: ConversationState,
    orchestrator: Orchestrator,
    input: AppAuthorInput,
    *,
    settle: bool,
) -> AsyncIterator[Any]:
    agent = orchestrator.agents.get(AGENT)
    if agent is None:
        return
    async for item in AppAuthor(agent).run(
        input, _ports(context, orchestrator), auth=context.auth, stream=context.stream,
    ):
        if isinstance(item, AppAuthorOutput):
            # Kept the moment it arrives: on a failed run it comes just before
            # the error, and what it records (a part in the app) must survive.
            _keep(context, item)
        else:
            yield item
    if settle:
        transition(state, context)


def _keep(context: AgentContext, output: AppAuthorOutput) -> None:
    """The author's output, as the chat keeps it."""
    outputs = context.agent_outputs
    if output.reply:
        outputs["result"] = {"text": output.reply}
    if output.card_call:
        outputs["pending_approval"] = [output.card_call]
        outputs["pending_preview"] = output.card_preview or {}
    if output.question:
        outputs["clarification"] = {"items": output.question}
    if output.saved:
        outputs["saved_workflow"] = output.saved
    if output.built_part:
        outputs["built_part"] = output.built_part
    if output.building_part:
        outputs["building_part"] = output.building_part
    if output.resolved:
        outputs["plan_resolution"] = output.resolved
    if output.created_app:
        context.app_id = output.created_app["id"]
        outputs["created_app"] = output.created_app["id"]
        outputs["created_app_name"] = output.created_app["name"]
    if output.focus is not None:
        context.focus_ref = output.focus
        context.focus_moved = True
    context.plan = output.plan
    outputs[_WAITING] = (output.waiting, output.waiting_for)


# ── What the chat engine calls ──


def resume(
    context: AgentContext,
    state: ConversationState,
    orchestrator: Orchestrator,
    pending: dict[str, Any],
    response: dict[str, Any],
) -> AsyncIterator[Any]:
    """The answer to one of the author's cards."""
    answer = CardAnswer(
        card_id=str(response.get("tool_call_id") or pending.get("tool_call_id") or ""),
        approved=bool(response.get("approved")),
        operations=list(response.get("operations") or []),
        reason=str(response.get("reason") or ""),
    )
    return _run(
        context, state, orchestrator, _input(context, waiting=pending, answer=answer), settle=True,
    )


def intercept(
    context: AgentContext, state: ConversationState, orchestrator: Orchestrator,
) -> AsyncIterator[Any] | None:
    """A turn the author takes before the intent agent: the answer to a part
    builder's open question, or "Continue building" pressed on the checklist."""
    if context.metadata.get("card_response"):
        return None
    question = state.pending_question()
    if AppAuthor.answers_question(question, context.user_message):
        return _run(
            context, state, orchestrator, _input(context, waiting=question), settle=True,
        )
    asked = context.metadata.get("continue_build")
    if isinstance(asked, dict):
        return _run(
            context, state, orchestrator,
            _input(context, waiting=question, continue_build=asked), settle=True,
        )
    return None


def handle(
    context: AgentContext, state: ConversationState, orchestrator: Orchestrator,
) -> AsyncIterator[Any]:
    """A message the intent agent routed to the author."""
    waiting = (state.pending_card() or state.pending_question()) if state is not None else None
    return _run(context, state, orchestrator, _input(context, waiting=waiting), settle=False)


def transition(state: ConversationState, context: AgentContext) -> None:
    """Keep what the author left waiting; with no author run this turn, an
    open question stays open and the rest settles as on every chat."""
    if _WAITING in context.agent_outputs:
        waiting, waiting_for = context.agent_outputs[_WAITING]
        if waiting_for == "card":
            state.wait_on_card(waiting)
        elif waiting_for == "question":
            state.wait_on_question(waiting)
        else:
            outcome.settle_idle(state, context)
        return
    if open_question := state.pending_question():
        state.wait_on_question(open_question)
        return
    outcome.apply_transition(state, context)
