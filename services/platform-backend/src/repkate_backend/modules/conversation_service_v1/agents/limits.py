"""What one agent may spend in a run. Whoever builds the agent sets these;
agents never read settings themselves."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic_ai.usage import UsageLimits


@dataclass(frozen=True, slots=True)
class Limits:
    #: Model requests and tool calls one run may make.
    requests: int = 20
    tool_calls: int = 30
    #: Messages of history kept as they are; older ones fold into one summary.
    history: int = 20

    def usage(self) -> UsageLimits:
        return UsageLimits(request_limit=self.requests, tool_calls_limit=self.tool_calls)


DEFAULT_LIMITS = Limits()


def usage_of(agent: Any) -> UsageLimits:
    """An agent's caps; a stand-in without its own runs on the defaults."""
    return (getattr(agent, "limits", None) or DEFAULT_LIMITS).usage()
