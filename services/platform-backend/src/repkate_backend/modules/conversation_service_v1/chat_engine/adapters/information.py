"""The chat's adapter for the information agent: the turn's question in, its
answer back as the turn's reply."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from ...agents.information import Information, InformationInput, InformationOutput, InformationPorts

if TYPE_CHECKING:
    from ...runtime.context import AgentContext
    from ...runtime.state import ConversationState
    from ..orchestrator import Orchestrator

AGENT = "information"


async def handle(
    context: AgentContext, state: ConversationState | None, orchestrator: Orchestrator,
) -> AsyncIterator[Any]:
    agent = orchestrator.agents.get(AGENT)
    if agent is None:
        return
    ports = context.ports
    input = InformationInput(
        request=context.user_message, intent=dict(context.intent_summary),
        trace_id=context.conversation_id,
    )
    async for item in Information(agent).run(
        input,
        InformationPorts(
            workflow=ports.workflow if ports else None,
            capability=ports.capability if ports else None,
            execution=getattr(ports, "execution", None),
        ),
        auth=context.auth,
        stream=context.stream,
    ):
        if isinstance(item, InformationOutput):
            if item.reply:
                context.agent_outputs["result"] = {"text": item.reply}
        else:
            yield item
