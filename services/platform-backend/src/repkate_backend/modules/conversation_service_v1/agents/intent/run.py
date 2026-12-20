"""The intent agent as one independent agent: a message in, live events and
the kind of request out."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from .. import leg as legs
from ..events import TurnStream
from .agent import IntentAgent
from .contract import IntentInput, IntentOutput
from .deps import IntentDeps


class Intent:
    def __init__(self, agent: IntentAgent) -> None:
        self.agent = agent

    async def run(
        self, input: IntentInput, *, stream: TurnStream | None = None,
    ) -> AsyncIterator[Any]:
        """Live events while it works, then its `IntentOutput` last."""
        deps = IntentDeps(
            facts=input.facts, user_message=input.request, metadata=dict(input.suggestion),
            message_history=list(input.history), stream=stream or TurnStream(),
            conversation_id=input.trace_id,
        )
        async for event in legs.stream_agent_leg(self.agent, deps, None, carries_history=True):
            yield event
        yield IntentOutput(
            intent_type=deps.intent_type,
            fields=dict(deps.intent_summary),
            reply=str((deps.agent_outputs.get("result") or {}).get("text") or ""),
        )
