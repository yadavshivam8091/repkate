"""Intent Agent — classifies the message. Nothing else. Emits a TYPE (+ the few slots its schema declares); no summary of the work, no"""


from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic_ai import Agent, RunContext

from repkate_backend.core.logging import get_logger
from repkate_backend.shared.llm.ports import LlmModelPort

from ..kit import capabilities
from ..limits import DEFAULT_LIMITS, Limits
from .contract import VERSION
from .deps import IntentDeps
from .schemas.registry import IntentSchema

logger = get_logger(__name__)

_PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8").strip()


class IntentAgent:
    """Classify user message → typed intent. The ONLY job is picking a type;
    everything downstream receives the user's own words, never a paraphrase."""

    agent_name = "Chat Intent Agent"
    #: Budget for the empty-clarifications backstop below — a small deterministic
    #: correction, not a re-derivation.
    _MAX_RETRIES = 2

    def __init__(self, model_provider: LlmModelPort, limits: Limits = DEFAULT_LIMITS) -> None:
        self.limits = limits
        self._agent = self._build_agent(model_provider, limits)

    # ── Public API ──

    @property
    def agent(self) -> Agent[IntentDeps, str]:
        return self._agent

    def build_prompt(self, context: IntentDeps, state: Any) -> str:
        parts: list[str] = []
        if context.metadata:
            parts.append(
                "The user tapped a suggestion that carried this data — treat these "
                "as already answered and do not ask for them again:\n"
                f"{json.dumps(context.metadata, indent=2)}"
            )
        parts.append(f"User message: {context.user_message}")
        return "\n\n".join(parts)

    def apply_result(self, context: IntentDeps, intent: Any) -> None:
        context.intent_type = getattr(intent, "intent", "")
        context.intent_summary = intent.model_dump()
        # THE ROUTER NEVER BLOCKS. Every question the model tried to ask here
        # (live regression: "which email account?", "which Slack workspace?",
        # one per turn) belongs to the plan card — the authoring flow discovers
        # what's missing by dry-running the real plan, and connections ride the
        # card too. A routing-level pause is always worse than routing.
        if not context.intent_summary.get("ready", True):
            logger.info(
                "intent_clarification_suppressed",
                conversation_id=context.conversation_id,
                dropped=[
                    getattr(item, "key", "?")
                    for item in getattr(intent, "clarifications", [])
                ],
            )
        context.intent_summary["ready"] = True
        context.intent_summary["clarifications"] = []

        # Chit-chat: `reply` IS the turn's answer, so record it as the result and
        # let the turn end here — there is no target agent to route to.
        reply = getattr(intent, "reply", None)
        if reply:
            context.agent_outputs["result"] = {"text": str(reply)}

        logger.info(
            "intent_resolved",
            conversation_id=context.conversation_id,
            intent_type=context.intent_type,
        )

    # ── Agent setup ──

    @classmethod
    def _build_agent(cls, model_provider: LlmModelPort, limits: Limits) -> Agent[IntentDeps, str]:
        agent = Agent[IntentDeps, str](
            model_provider.get_model(),
            name=cls.agent_name,
            # No `str` member: GeneralMessageIntent carries the chit-chat reply,
            # so structure is always enforced. NO TOOLS: a classifier that can
            # search the catalog starts answering instead of routing.
            output_type=IntentSchema,
            system_prompt=_PROMPT,
            model_settings=model_provider.get_model_settings(),
            retries=cls._MAX_RETRIES,
            capabilities=capabilities("intent", version=VERSION, prompt=_PROMPT, limits=limits),
        )
        cls._register_instructions(agent)
        return agent

    @staticmethod
    def _register_instructions(agent: Agent[IntentDeps, str]) -> None:
        @agent.instructions
        def session_facts(ctx: RunContext[IntentDeps]) -> str:
            """The facts classification actually needs — stated, not asked,
            and the caller's to state: the app and its pieces, or the bound
            workflow and its kind, and the user's timezone, so time wording is
            never a question."""
            return ctx.deps.facts

