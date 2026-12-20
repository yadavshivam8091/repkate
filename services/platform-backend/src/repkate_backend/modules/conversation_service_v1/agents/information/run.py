"""The information agent as one independent agent: a question in, live events
and an answer out."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from .. import leg as legs
from ..events import TurnStream
from ..toolbox.policy import guarded
from .agent import InformationAgent
from .contract import InformationInput, InformationOutput
from .deps import InformationDeps, InformationPorts


class Information:
    def __init__(self, agent: InformationAgent) -> None:
        self.agent = agent

    async def run(
        self,
        input: InformationInput,
        ports: InformationPorts,
        *,
        auth: Any = None,
        stream: TurnStream | None = None,
    ) -> AsyncIterator[Any]:
        """Live events while it works, then its `InformationOutput` last."""
        deps = InformationDeps(
            ports=guarded(ports), auth=auth, intent=dict(input.intent), user_message=input.request,
            stream=stream or TurnStream(), conversation_id=input.trace_id,
        )
        async for event in legs.stream_agent_leg(self.agent, deps, None):
            yield event
        reply = (deps.agent_outputs.get("result") or {}).get("text") or ""
        yield InformationOutput(reply=str(reply))
