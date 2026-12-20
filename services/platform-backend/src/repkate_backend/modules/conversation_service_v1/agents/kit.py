"""What every agent is built with: history kept short, its tools held to the tool
policy, and one trace span per run."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ModelResponse

from .compaction import compaction
from .limits import Limits
from .toolbox.policy import ToolPolicy


def capabilities(
    agent: str, *, version: str, prompt: str, limits: Limits,
) -> list[AbstractCapability[Any]]:
    return [compaction(limits.history), ToolPolicy(), Traced(agent, version=version, prompt=prompt)]


@dataclass
class Traced(AbstractCapability[Any]):
    """A span per run: which agent (name, contract version, prompt version), for
    which chat turn, and its tokens and cost."""

    agent: str
    version: str
    prompt: str = field(repr=False)

    async def wrap_run(self, ctx: Any, *, handler: Any) -> Any:
        metadata = ctx.metadata or {}
        attributes = {
            "agent": self.agent,
            "agent.version": self.version,
            "agent.prompt_version": hashlib.sha256(self.prompt.encode()).hexdigest()[:12],
            "trace_id": getattr(ctx.deps, "conversation_id", "") or metadata.get("trace_id", ""),
            "message_id": getattr(ctx.deps, "message_id", ""),
        }
        with ctx.tracer.start_as_current_span(f"agent {self.agent}", attributes=attributes) as span:
            try:
                result = await handler()
            finally:
                # Tokens are counted as the run goes, so a failed run records them too.
                usage = ctx.usage
                span.set_attributes({
                    "usage.requests": usage.requests,
                    "usage.tool_calls": usage.tool_calls,
                    "usage.input_tokens": usage.input_tokens,
                    "usage.output_tokens": usage.output_tokens,
                })
            if (cost := run_cost(result.new_messages())) is not None:
                span.set_attribute("cost_usd", cost)
            return result


def run_cost(messages: list[Any]) -> float | None:
    """What these model responses cost, in USD; None when a model has no price."""
    total = 0.0
    for message in messages:
        if isinstance(message, ModelResponse):
            try:
                total += float(message.cost().total_price)
            except LookupError:
                return None
    return total
