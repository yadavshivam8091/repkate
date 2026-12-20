"""Run the workflow-vs-agent kind classifier over `cases.jsonl` and score it.

WHAT THIS MEASURES — read before quoting the number.

This scores the REAL classifier's rule. `KindClassifier`
(`conversation_service_v1/chat_engine/agents/kind_classifier.py`) runs on the
first authoring turn of a from-scratch session and writes `session.kind`; this
runner loads the same prompt file, on the same model, showing the agent only the
one-line `request` — which is all the production classifier sees either.

What it still is NOT: the production call path. `_turn_kind` decides WHETHER to
classify (bound session, template session and second turns all skip it) and that
branch is covered by `tests/unit/test_conversation_v1_kind_classification.py`,
not here. This file answers one question only: how good is the rule text.

Run:
    uv run python -m evals.classifier.run
    EVAL_LIMIT=20 uv run python -m evals.classifier.run
    EVAL_MODEL=gpt-4o EVAL_CONCURRENCY=4 uv run python -m evals.classifier.run
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

#: Which set to score. `cases.jsonl` is the 123 real business scenarios;
#: `edge_cases.jsonl` is the hand-written set that probes the classifier
#: itself — explicit asks, vague one-liners, and the wordings that fooled it.
CASES_PATH = Path(__file__).with_name(os.environ.get("EVAL_CASES", "cases.jsonl"))

#: The LABELS in the case files, and the stored row_kinds. Not what the model is
#: asked to say — see `Decision` in `build_agent`, which uses `agent` because
#: `agent_workflow` shares a token with `workflow` and reads as a kind of it.
Kind = Literal["workflow", "agent_workflow"]
KINDS: tuple[Kind, Kind] = ("workflow", "agent_workflow")
#: Model-facing label -> label used in the case files.
STORED: dict[str, str] = {"workflow": "workflow", "agent": "agent_workflow"}

#: THE PRODUCTION RULE, read from the file the real classifier runs on. Not a
#: copy: a rule text that drifted from `KindClassifier`'s prompt would make this
#: eval report a score for something nobody ships.
def _rule() -> str:
    from repkate_backend.modules.conversation_service_v1.chat_engine.prompts import (
        load_prompt,
    )

    return load_prompt("kind_prompt.md")


@dataclass
class Result:
    case: dict[str, Any]
    got: str | None = None
    error: str = ""
    seconds: float = 0.0


@dataclass
class Matrix:
    """2x2 counts keyed (expected, got)."""

    counts: dict[tuple[str, str], int] = field(default_factory=dict)

    def add(self, expected: str, got: str) -> None:
        self.counts[(expected, got)] = self.counts.get((expected, got), 0) + 1

    def render(self) -> str:
        width = max(len(k) for k in KINDS) + 2
        head = "expected \\ got".ljust(20) + "".join(k.rjust(width + 4) for k in KINDS)
        lines = [head, "-" * len(head)]
        for expected in KINDS:
            row = expected.ljust(20)
            for got in KINDS:
                row += str(self.counts.get((expected, got), 0)).rjust(width + 4)
            lines.append(row)
        return "\n".join(lines)


def load_cases() -> list[dict[str, Any]]:
    if not CASES_PATH.exists():
        raise SystemExit(
            f"{CASES_PATH} missing — run: uv run python -m evals.classifier.dataset"
        )
    with CASES_PATH.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def build_agent() -> Any:
    """A minimal pydantic-ai agent on the model the classifier actually ships on.

    Model config comes from `settings.authoring_llm` — the same three fields
    `KindClassifier` is constructed with in `conversation_service_v1.module` —
    so this measures the rule text on the model that will run it. Point it at
    `conversation_llm` and the eval scores something nobody ships.
    """
    from pydantic import BaseModel
    from pydantic_ai import Agent

    from repkate_backend.core.config import get_settings
    from repkate_backend.shared.llm.factory import resolve_adapter

    class Decision(BaseModel):
        # Generated first, on purpose: the model must name the part of the
        # sequence nobody could write down before it may answer `agent`.
        unlistable_part: str = ""
        kind: Literal["workflow", "agent"]

    config = get_settings().authoring_llm
    if override := os.environ.get("EVAL_MODEL"):
        config = config.model_copy(update={"model": override})
    # Reasoning models need their effort set with them: the same rule text scores
    # differently at "minimal" than at "high", so a model swap alone would compare
    # two things at once. `resolve_adapter` turns this into provider settings.
    if effort := os.environ.get("EVAL_REASONING_EFFORT"):
        config = config.model_copy(update={"reasoning_effort": effort})
    if not config.api_key:
        raise SystemExit(
            "no API key for authoring_llm — set AUTHORING_LLM__API_KEY in .env"
        )

    provider = resolve_adapter(config, caller="classifier_eval")
    agent = Agent(
        provider.get_model(),
        name="Kind Classifier (proxy)",
        output_type=Decision,
        system_prompt=_rule(),
        model_settings=provider.get_model_settings(),
        retries=2,
    )
    return agent, config.model_id, config.reasoning_effort


async def classify(agent: Any, case: dict[str, Any], sem: asyncio.Semaphore) -> Result:
    result = Result(case=case)
    started = time.monotonic()
    async with sem:
        try:
            run = await asyncio.wait_for(agent.run(case["request"]), timeout=120)
            # The production guard, mirrored: `agent` without a named
            # unlistable part is a `workflow`. Then map to the case labels.
            out = run.output
            named = bool(out.unlistable_part.strip())
            result.got = "agent_workflow" if (out.kind == "agent" and named) else "workflow"
        except Exception as exc:  # noqa: BLE001 - an error is a data point, not a crash
            result.error = f"{type(exc).__name__}: {exc}"
    result.seconds = time.monotonic() - started
    return result


def report(results: list[Result]) -> None:
    scored = [r for r in results if r.got]
    errors = [r for r in results if not r.got]

    matrix = Matrix()
    for r in scored:
        matrix.add(r.case["label"], r.got or "")

    hits = sum(1 for r in scored if r.got == r.case["label"])
    total = len(scored)
    pct = (100.0 * hits / total) if total else 0.0

    print("\n" + "=" * 72)
    print(f"ACCURACY  {hits}/{total}  ({pct:.1f}%)")
    if errors:
        print(f"          {len(errors)} case(s) errored and are excluded")
    print("=" * 72)

    print("\nCONFUSION MATRIX\n")
    print(matrix.render())

    # Per-class recall matters far more than accuracy here: the label
    # distribution is heavily skewed, so "always workflow" already scores high.
    print("\nPER-CLASS RECALL\n")
    for kind in KINDS:
        rows = [r for r in scored if r.case["label"] == kind]
        got = sum(1 for r in rows if r.got == kind)
        share = (100.0 * got / len(rows)) if rows else 0.0
        print(f"  {kind:<16} {got}/{len(rows)}  ({share:.1f}%)")
    baseline = [r for r in scored if r.case["label"] == "workflow"]
    if scored:
        print(
            f"\n  majority-class baseline (always 'workflow'): "
            f"{len(baseline)}/{len(scored)} ({100.0 * len(baseline) / len(scored):.1f}%)"
        )

    print("\nACCURACY BY LABEL CONFIDENCE\n")
    for confidence in ("high", "low"):
        rows = [r for r in scored if r.case["label_confidence"] == confidence]
        got = sum(1 for r in rows if r.got == r.case["label"])
        share = (100.0 * got / len(rows)) if rows else 0.0
        print(f"  {confidence:<6} {got}/{len(rows)}  ({share:.1f}%)")

    misses = [r for r in scored if r.got != r.case["label"]]
    print(f"\nMISSES ({len(misses)})\n" + "-" * 72)
    for r in misses:
        case = r.case
        print(f"\n[{case['id']}] {case['name']}  ({case['category']})")
        print(f"  request:    {case['request']}")
        print(f"  expected:   {case['label']}  ({case['label_confidence']} confidence)")
        print(f"  got:        {r.got}")
        print(f"  why that label: {case['label_reason']}")

    if errors:
        print(f"\nERRORS ({len(errors)})\n" + "-" * 72)
        for r in errors:
            print(f"  [{r.case['id']}] {r.error}")


async def main() -> int:
    cases = load_cases()
    if limit := os.environ.get("EVAL_LIMIT"):
        cases = cases[: int(limit)]

    agent, model_id, resolved_effort = build_agent()
    sem = asyncio.Semaphore(int(os.environ.get("EVAL_CONCURRENCY", "8")))

    # The RESOLVED effort, not the env override — printing the override showed
    # "-" while the adapter was in fact sending low, which read as a bug.
    print(f"model: {model_id}   reasoning: {resolved_effort or '-'}   cases: {len(cases)}")
    print("rule: chat_engine/prompts/kind_prompt.md (the production prompt)")
    started = time.monotonic()
    results = await asyncio.gather(*(classify(agent, c, sem) for c in cases))
    elapsed = time.monotonic() - started

    report(list(results))
    print(f"\nwall clock: {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
