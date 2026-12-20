"""Running one agent leg — the only place a chat agent is actually invoked."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from pydantic_ai import AgentRunResultEvent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.tools import DeferredToolResults

from repkate_backend.core.logging import get_logger

from .events import ProgressStatus, ProgressStep, TurnEvent, layout, progress
from .limits import usage_of

if TYPE_CHECKING:
    from .contract import TargetAgent

log = get_logger(__name__)


def drained_progress(context: Any) -> list[TurnEvent]:
    """Whatever a leg reported from inside itself (see `TurnStream`), as events:
    stages it passed through, and any screen it composed."""
    events: list[TurnEvent] = [
        progress(ProgressStep(step), ProgressStatus(status))
        for step, status in context.stream.drain()
    ]
    events += [
        marker
        for app_id, section, spec in context.stream.drain_layouts()
        if (marker := layout(app_id, section, spec)) is not None
    ]
    return events


async def stream_agent_leg(
    target: TargetAgent,
    context: Any,
    state: Any,
    *,
    carries_history: bool = False,
    resume: tuple[list[ModelMessage], DeferredToolResults] | None = None,
) -> AsyncIterator[Any]:
    """Generic single-agent leg runner — reused for every agent, intent or
    target. `context` doubles as the pydantic-ai `deps` object. Owns the full
    build-prompt -> run -> apply-result dance so callers (Orchestrator, the
    handlers) never touch an agent's prompt-building directly.

    `carries_history` belongs to the intent leg alone — a target agent gets the
    typed intent and nothing else. `resume` continues a paused deferred tool
    call instead of starting fresh: (history ending in the pending call, the
    user's ToolApproved/ToolDenied answer) — no prompt is built.

    Also drains `context.stream` around every native event, which is how stages
    reported from deep inside the agent (the output validator's validating /
    saving) reach the wire — they can't yield from there themselves.
    """
    agent_name = getattr(target.agent, "name", None) or type(target).__name__
    try:
        if resume is not None:
            history, results = resume
            run_kwargs: dict[str, Any] = {
                "message_history": history, "deferred_tool_results": results,
            }
            prompt = None
        else:
            run_kwargs = {
                "message_history": context.message_history if carries_history else None,
            }
            prompt = context.prompt_override or target.build_prompt(context, state)
        async with target.agent.run_stream_events(
            prompt,
            deps=context,
            usage_limits=usage_of(target),
            **run_kwargs,
        ) as events:
            async for event in events:
                for marker in drained_progress(context):
                    yield marker
                if isinstance(event, AgentRunResultEvent):
                    target.apply_result(context, event.result.output)
                yield event
    except Exception:
        # Schema/tool-arg failures are retried inside pydantic-ai, so only
        # "Exceeded maximum output retries" escapes — the traceback has the cause.
        log.exception(
            "agent_leg_failed",
            agent=agent_name,
            conversation_id=context.conversation_id,
            intent_type=getattr(context, "intent_type", "") or None,
        )
        raise
    # Anything reported after the final native event (or by a leg that streamed
    # nothing at all) still has to land.
    for marker in drained_progress(context):
        yield marker
