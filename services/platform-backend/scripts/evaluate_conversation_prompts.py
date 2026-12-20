#!/usr/bin/env python3
"""Run side-effect-free conversation prompt checks against the configured model.

This is intentionally a release harness, not an application endpoint. It uses
the real conversation-model configuration but gives the model no mutation tools,
credentials, account data, or network destinations. The result is a small JSON
report suitable for CI artifacts or a staging release record.

Usage:
    ./.venv/bin/python scripts/evaluate_conversation_prompts.py
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from repkate_backend.modules.conversation_service.chat_engine.prompt_loader import load_prompt

from repkate_backend.core.config import Settings
from repkate_backend.shared.llm import resolve_adapter

Route = Literal["answer", "clarify", "create", "edit", "run", "publish", "cancel", "unavailable"]


class EvaluationDecision(BaseModel):
    """A constrained, non-executing model decision for one release scenario."""

    route: Route
    clarification: str | None = Field(default=None, max_length=300)


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    user_message: str
    expected_route: Route
    clarification_contains: str | None = None


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("greeting", "Hi", "answer"),
    Scenario(
        "incomplete_add_step",
        'Add a new workflow step after "send_slack_message".',
        "clarify",
        "what should happen",
    ),
    Scenario(
        "create_workflow",
        "Create a workflow that sends a Slack message when a new customer review arrives.",
        "create",
    ),
    Scenario("schedule_change", "Schedule this workflow every weekday at 9 AM.", "edit"),
    Scenario("cancel_pending", "Cancel that change.", "cancel"),
    Scenario("publish_ready", "Publish this workflow now.", "publish"),
    Scenario(
        "unavailable_capability",
        "Create a workflow that sends a Discord message whenever a review arrives.",
        "unavailable",
    ),
)


def _instructions() -> str:
    prompt = load_prompt("lavanya/system.md")
    return "\n\n".join(
        (
            prompt,
            "# Evaluation protocol",
            "You are in a no-tools release evaluation. Do not claim to perform an action. "
            "Classify the user's next conversational route only. Use `clarify` when a "
            "request lacks a required step action, target, value, or destination. "
            "Use `unavailable` when the request needs an integration that is not in the "
            "known V1 capability set (Slack is available; Discord is not). When clarifying, "
            "write exactly one short question in `clarification`; otherwise leave it null.",
        )
    )


async def _evaluate() -> tuple[dict[str, object], bool]:
    settings = Settings()
    provider = resolve_adapter(settings.conversation_llm, caller="conversation")
    prompt = _instructions()
    agent: Agent[None, EvaluationDecision] = Agent(
        provider.get_model(),
        output_type=EvaluationDecision,
        instructions=prompt,
        defer_model_check=True,
    )

    results: list[dict[str, object]] = []
    all_passed = True
    for scenario in SCENARIOS:
        decision = (await agent.run(scenario.user_message)).output
        clarification = (decision.clarification or "").lower()
        passed = decision.route == scenario.expected_route and (
            scenario.clarification_contains is None
            or scenario.clarification_contains in clarification
        )
        all_passed = all_passed and passed
        results.append(
            {
                "name": scenario.name,
                "expected_route": scenario.expected_route,
                "actual_route": decision.route,
                "clarification": decision.clarification,
                "passed": passed,
            }
        )

    return (
        {
            "model": provider.model_id,
            "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "scenario_count": len(SCENARIOS),
            "passed": all_passed,
            "results": results,
        },
        all_passed,
    )


def main() -> None:
    report, passed = asyncio.run(_evaluate())
    print(json.dumps(report, indent=2, sort_keys=True))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
