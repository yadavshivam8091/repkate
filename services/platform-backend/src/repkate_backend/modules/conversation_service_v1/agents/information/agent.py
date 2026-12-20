"""Information Agent — answers read-only questions about workflows, runs and
what can be connected."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic_ai import Agent as PydanticAgent

from repkate_backend.shared.llm.ports import LlmModelPort

from ..kit import capabilities
from ..limits import DEFAULT_LIMITS, Limits
from ..toolbox import capability_tools, run_tools, workflow_tools
from .contract import VERSION
from .deps import InformationDeps

_PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8").strip()


class InformationAgent:

    @staticmethod
    def intent_type() -> str:
        return "information"

    def __init__(self, model_provider: LlmModelPort, limits: Limits = DEFAULT_LIMITS) -> None:
        self.limits = limits
        self._agent = PydanticAgent[InformationDeps, str](
            model_provider.get_model(),
            name="Workflow Information Agent",
            system_prompt=_PROMPT,
            model_settings=model_provider.get_model_settings(),
            capabilities=capabilities("information", version=VERSION, prompt=_PROMPT, limits=limits),
        )
        workflow_tools.register(self._agent)
        run_tools.register(self._agent)
        # "Can you connect to X?" is an information question — answered from the
        # catalog, honestly, without ever routing through authoring.
        capability_tools.register(self._agent)

    @property
    def agent(self) -> PydanticAgent[InformationDeps, str]:
        return self._agent

    def build_prompt(self, context: InformationDeps, state: Any) -> str:
        if context.intent:
            return f"Intent to fulfill:\n{json.dumps(context.intent, indent=2)}"
        return f"Question: {context.user_message}"

    def apply_result(self, context: InformationDeps, output: Any) -> None:
        context.agent_outputs["result"] = {"text": output}
