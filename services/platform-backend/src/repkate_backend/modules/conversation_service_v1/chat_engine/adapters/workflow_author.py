"""The workflow chat's adapter for the document authors (workflow, agent).

The chat's turn becomes the author's input — the bound document, its draft
version, the template it started from — and the author's output becomes the
chat's again: the reply, the card, the save. What only the chat does stays here:
a template's card (resumed by code), the side panel, the bridge into an app,
and the offer to publish.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from ...agents.authoring import AuthorInput, AuthorOutput, AuthorPorts, DocumentAuthor
from ...agents.contract import CardAnswer
from ...agents.events import ProgressStatus, ProgressStep, open_panel, progress
from .. import outcome
from ..template_setup import resume_template_plan

if TYPE_CHECKING:
    from ...runtime.context import AgentContext
    from ...runtime.state import ConversationState
    from ..orchestrator import Orchestrator

AGENTS = ("workflow_authoring", "agent_workflow_authoring")


def _input(context: AgentContext, **extra: Any) -> AuthorInput:
    return AuthorInput(
        request=context.prompt_override or context.user_message,
        document=dict(context.workflow_json),
        workflow_id=context.workflow_id,
        version_id=context.draft_version_id,
        template_id=context.origin_template_id,
        history=list(context.message_history),
        timezone=context.user_timezone,
        one_question_per_turn=context.subject.one_question_per_turn,
        trace_id=context.conversation_id,
        message_id=context.message_id,
        **extra,
    )


def ports_of(context: AgentContext) -> AuthorPorts:
    ports = context.ports
    return AuthorPorts(
        capability=ports.capability if ports else None,
        workflow=ports.workflow if ports else None,
        catalog=ports.catalog if ports else None,
    )


def keep(context: AgentContext, output: AuthorOutput) -> None:
    """The author's output, as the chat keeps it."""
    outputs = context.agent_outputs
    if output.reply:
        outputs["result"] = {"text": output.reply}
    if output.card_call:
        outputs["pending_approval"] = [output.card_call]
        outputs["pending_preview"] = output.card_preview or {}
    if output.question:
        outputs["clarification"] = {"items": output.question}
    if output.resolved:
        outputs["plan_resolution"] = output.resolved
    if saved := output.saved:
        outputs["saved_workflow"] = saved
        # The session's document is now the saved one.
        context.workflow_id = str(saved.get("workflow_id") or context.workflow_id)
        context.draft_version_id = str(saved.get("version_id") or context.draft_version_id)


async def _author_run(
    context: AgentContext, orchestrator: Orchestrator, name: str, input: AuthorInput,
) -> AsyncIterator[Any]:
    agent = orchestrator.agents.get(name)
    if agent is None:
        return
    async for item in DocumentAuthor(agent).run(
        input, ports_of(context), auth=context.auth, stream=context.stream,
    ):
        if isinstance(item, AuthorOutput):
            keep(context, item)
        else:
            yield item


# ── What the chat engine calls ──


def handle(
    context: AgentContext, state: ConversationState | None, orchestrator: Orchestrator,
) -> AsyncIterator[Any]:
    """A message the intent agent routed to an author."""
    name = context.subject.agent_for(context.intent_type, context.kind) or ""
    return _author_run(context, orchestrator, name, _input(context))


async def resume(
    context: AgentContext,
    state: ConversationState,
    orchestrator: Orchestrator,
    pending: dict[str, Any],
    response: dict[str, Any],
) -> AsyncIterator[Any]:
    """The answer to a pending card: a template's (applied by code) or an
    author's paused call."""
    yield progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.ACTIVE)
    if pending.get("template_id"):
        async for event in resume_template_plan(context, pending, response):
            yield event
    else:
        name, tool = context.subject.authoring_route(context.kind)
        answer = CardAnswer(
            card_id=str(response.get("tool_call_id") or pending.get("tool_call_id") or ""),
            approved=bool(response.get("approved")),
            operations=list(response.get("operations") or []),
            reason=str(response.get("reason") or ""),
        )
        waiting = {**pending, "tool": tool}
        async for event in _author_run(
            context, orchestrator, name, _input(context, waiting=waiting, answer=answer),
        ):
            yield event
    yield progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.DONE)
    if saved := context.agent_outputs.get("saved_workflow"):
        yield open_panel(saved["workflow_id"], saved.get("version_id"))
        if bridged := await context.subject.on_saved(context):
            yield bridged
        if offer := outcome.offer_execution(context):
            yield offer
    async for event in outcome.finish_resume(context, state, pending, transition):
        yield event


def intercept(
    context: AgentContext, state: ConversationState, orchestrator: Orchestrator,
) -> AsyncIterator[Any] | None:
    """A workflow chat has no open question of its own to answer — every
    message is classified."""
    return None


def transition(state: ConversationState, context: AgentContext) -> None:
    outcome.apply_transition(state, context)
