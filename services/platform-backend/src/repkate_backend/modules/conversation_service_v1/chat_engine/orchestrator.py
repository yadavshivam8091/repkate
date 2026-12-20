"""Orchestrator — the chat's agents, and deterministic dispatch to them. No LLM
for routing: the session's subject names the agent for the turn's intent, and
that agent runs through its adapter, which turns the chat's state into the
agent's own input and its output back."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..runtime.context import AgentContext
    from ..runtime.state import ConversationState


class Orchestrator:
    def __init__(
        self,
        agents: dict[str, Any],
        *,
        adapters: dict[str, Any] | None = None,
        kind_classifier: Any = None,
    ) -> None:
        #: One instance of each agent, keyed by its registry name.
        self.agents = agents
        self.adapters = adapters if adapters is not None else _default_adapters()
        #: Picks a new part's kind (workflow or assistant) for the app author.
        self.kind_classifier = kind_classifier

    def owns_outcome(self, context: AgentContext) -> bool:
        """True when the agent answering this turn shows its own card or
        question, so the chat must not show them again."""
        name = context.subject.agent_for(context.intent_type, context.kind) or ""
        adapter = self.adapters.get(name)
        return name in self.agents and bool(getattr(adapter, "OWNS_OUTCOME", False))

    async def run(
        self, context: AgentContext, state: ConversationState | None,
    ) -> AsyncIterator[Any]:
        # The classifier emits a TYPE; which agent answers it is the session
        # subject's call (`subjects/`): the workflow subject splits authoring on
        # the kind, the app subject sends every non-execution turn to the app
        # author. Execution and a workflow chat's small talk have no agent.
        name = context.subject.agent_for(context.intent_type, context.kind) or ""
        adapter = self.adapters.get(name)
        if name not in self.agents or adapter is None:
            return
        async for event in adapter.handle(context, state, self):
            yield event


def _default_adapters() -> dict[str, Any]:
    from .adapters import app_author, information, workflow_author

    adapters: dict[str, Any] = {app_author.AGENT: app_author, information.AGENT: information}
    adapters.update(dict.fromkeys(workflow_author.AGENTS, workflow_author))
    return adapters
