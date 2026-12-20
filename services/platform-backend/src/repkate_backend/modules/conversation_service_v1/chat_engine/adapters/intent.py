"""The chat's adapter for the intent agent: the turn's message and the session's
facts in; the turn's intent (and any small-talk reply) back."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from ...agents.intent import Intent, IntentInput, IntentOutput

if TYPE_CHECKING:
    from ...agents.intent import IntentAgent
    from ...runtime.context import AgentContext


async def classify(context: AgentContext, agent: IntentAgent) -> AsyncIterator[Any]:
    input = IntentInput(
        request=context.user_message,
        facts=context.subject.session_facts(context),
        suggestion=dict(context.metadata),
        history=list(context.message_history),
        trace_id=context.conversation_id,
    )
    async for item in Intent(agent).run(input, stream=context.stream):
        if isinstance(item, IntentOutput):
            context.intent_type = item.intent_type
            context.intent_summary = dict(item.fields)
            if item.reply:
                context.agent_outputs["result"] = {"text": item.reply}
        else:
            yield item
