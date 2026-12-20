"""What a turn leaves behind: the card or question on screen, the publish/run
offer, the history entry, and where the conversation waits next.

Shared by every handler, so a card is shown, offered and persisted the same way
whichever path produced it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)

from ..agents.events import (
    Card,
    ProgressStatus,
    ProgressStep,
    TurnEvent,
    execution_offer,
    interaction,
    need_clarification,
    progress,
)
from .interactions import plan_approval_from_outputs

if TYPE_CHECKING:
    from collections.abc import Callable

    from ..runtime.context import AgentContext
    from ..runtime.state import ConversationState

#: Publish/run have no agent: the typed intent IS the instruction, and the frontend
#: performs the action. The turn's whole output is the card.
EXECUTION_INTENT_TYPE = "execution"


def record_turn(context: AgentContext) -> None:
    """Append the user's message and the answer to history — tool calls and schema
    objects are dropped so later turns don't replay this one's machinery."""
    answer = (context.agent_outputs.get("result") or {}).get("text")
    turn: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart(content=context.user_message)])
    ]
    if answer:
        turn.append(ModelResponse(parts=[TextPart(content=str(answer))]))
    context.message_history = [*context.message_history, *turn]


def pause_events(context: AgentContext) -> list[TurnEvent]:
    """The plan card or the question this turn leaves on screen, if any. The
    progress card narrates a plan's pause honestly — "waiting for your review",
    never a dimmed "Saving your draft" the turn will not do."""
    if plan := plan_approval_from_outputs(context.agent_outputs, workflow_id=context.workflow_id):
        return [
            interaction(plan),
            progress(ProgressStep.AWAITING_APPROVAL, ProgressStatus.NEEDS_INFO),
        ]
    if (asked := context.agent_outputs.get("clarification")) and asked.get("items"):
        return [need_clarification(asked["items"])]
    return []


def offer_execution(context: AgentContext) -> Card | None:
    """The publish/run card, from the only two things that can ask for one.

    A saved draft offers publishing it; an `execution` intent IS the request, and
    has no agent behind it — the card is the whole turn. Both are deterministic:
    nothing here decides whether publishing is a good idea.
    """
    saved = context.agent_outputs.get("saved_workflow")
    if context.intent_type == EXECUTION_INTENT_TYPE:
        action = str(context.intent_summary.get("action") or "publish")
    elif saved:
        action = "publish"
    else:
        return None
    workflow_id = (saved or {}).get("workflow_id") or context.workflow_id
    if not workflow_id:
        # Asked to publish or run when nothing has been built. Silence here made
        # the turn fall through to the generic "Done." — the worst possible reply,
        # because it says the opposite of what happened.
        if context.intent_type == EXECUTION_INTENT_TYPE:
            context.agent_outputs["result"] = {
                "text": (
                    f"There's no workflow to {action} yet — nothing has been saved "
                    "in this chat. Tell me what you'd like it to do and I'll build it."
                )
            }
        return None
    version_id = (saved or {}).get("version_id")
    context.agent_outputs["execution_offer"] = {
        "action": action, "workflow_id": workflow_id, "version_id": version_id,
    }
    return execution_offer(action, workflow_id, version_id)


# ── Plan approval: pause and resume ──
#
# The pause is TWO rows and nothing else: the card (a pending message part) and
# the pending card inside the session state. No run messages are persisted — the
# continuation reconstructs the two-message history the deferred call needs
# (user asked → model called the tool), so the pause survives restarts and
# deploys, and an unanswered card costs nothing to keep.


async def finish_resume(
    context: AgentContext,
    state: ConversationState,
    pending: dict[str, Any],
    transition: Callable[[ConversationState, AgentContext], None],
) -> AsyncIterator[Any]:
    """The tail every resume turn shares. A resume that chained into the next
    thing leaves its own card or question behind — that is the turn's real
    outcome, emitted and persisted exactly as a normal authoring turn's would
    be. Otherwise: an approve that did not go through keeps the card pending
    (the user fixes a value and approves again); a resolved card ends idle."""
    if paused := pause_events(context):
        for event in paused:
            yield event
        transition(state, context)
        return
    if not context.agent_outputs.get("saved_workflow") and not context.agent_outputs.get(
        "plan_resolution"
    ):
        state.wait_on_card(pending)
        return
    state.set_idle()


#: Dropped from the accumulated intent: they describe the ASKING, not what was
#: learned, and feeding them back invites the model to re-emit the same questions.
_TRANSIENT_INTENT_FIELDS = ("clarifications", "ready")


def _accumulated(intent_summary: dict[str, Any]) -> dict[str, Any]:
    """What we know so far — the filled fields only."""
    return {k: v for k, v in intent_summary.items() if k not in _TRANSIENT_INTENT_FIELDS}


def apply_transition(
    state: ConversationState,
    context: AgentContext,
    *,
    plan_extras: Callable[[AgentContext, dict[str, Any]], dict[str, Any]] | None = None,
) -> None:
    """Persist where this turn left the conversation. `plan_extras` is the
    scope's chance to put more on a pending card (see `turns/`)."""
    if pending := context.agent_outputs.get("pending_approval"):
        # The authoring leg paused on a plan. This (with the card part) IS the
        # pause — a new plan simply overwrites whatever was pending before.
        call = pending[0]
        plan: dict[str, Any] = {
            "tool_call_id": call["tool_call_id"],
            "operations": (call.get("args") or {}).get("operations") or [],
            "user_message": context.user_message,
        }
        # A template card resumes deterministically, not through the agent —
        # the id is both the marker and what the apply instantiates from.
        if template_id := context.agent_outputs.get("pending_template_id"):
            plan["template_id"] = template_id
        if plan_extras is not None:
            plan = plan_extras(context, plan)
        state.wait_on_card(plan)
        return
    carried = state.pending_card()
    if carried and context.intent_type in ("information", "general_message"):
        # An interjection ("what does this do?") answers the user and leaves
        # the pending card exactly as it was — still answerable.
        state.wait_on_card(carried)
        return
    settle_idle(state, context)


def settle_idle(state: ConversationState, context: AgentContext) -> None:
    """Nothing is waiting. Record what was acted on: a successful turn otherwise
    leaves no structured trace of the resolved intent, only the raw transcript."""
    state.set_idle(acted_on=_accumulated(context.intent_summary))
