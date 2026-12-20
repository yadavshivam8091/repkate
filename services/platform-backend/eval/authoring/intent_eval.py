"""Live eval of the IntentAgent — classification, step resolution, clarifications.

The layer every other corpus here skips: `cases.py`/`cases_catalog.py` feed the
authoring agent an already-resolved `IntentSummary`, so nothing in them can catch a
mis-resolved step target or a dead-end clarification. Both of those shipped as real
bugs in this session and both were INTERMITTENT — found by eyeballing 3-5 manual
runs, which is not a measurement. This makes them measurable.

Runs the real `IntentAgent` (production prompt, production instructions, production
guards) with fake ports, N times per case, and scores CONTRACTS rather than phrasing:

  resolve    named the expected step_ref, and did NOT ask which step
             (a confirmation question is fine — the confirmation gate requires one
             for every edit; only a which-step question fails this)
  ask        did NOT commit to a step, and asked with the candidates offered
  no_invent  referenced no step id the workflow lacks
  answerable ready:false always carries at least one clarification item

Run:
    EVAL_MODEL=gpt-5-mini EVAL_RUNS=5 uv run python -m eval.authoring.intent_eval
    EVAL_CASE=I_ask_ambiguous_same_capability uv run python -m eval.authoring.intent_eval
"""

from __future__ import annotations

import asyncio
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from scripts.eval.run import PRICING_PER_1M, _cost

from repkate_backend.modules.conversation_service_v1.chat_engine.agents.intent_agent import (
    IntentAgent,
    _unknown_step_refs,
)
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims

from .intent_cases import INTENT_CASES, IntentCase

#: 3, not 5: a single IntentAgent run costs ~10x an authoring run (reasoning tokens
#: on ambiguity — measured ~$0.014 and ~110s for the AP8-shaped case), so the
#: variance/spend tradeoff sits lower here. Raise it when chasing a specific flake.
DEFAULT_RUNS = 3
#: Generous because this agent makes 2+ tool calls per attempt (schema fetch,
#: capability lookup) and `retries=2` can triple that. 90s was too tight and
#: reported real passes as timeouts.
DEFAULT_TIMEOUT = 240.0
#: Cases run concurrently (like scripts/eval/run.py); runs WITHIN a case stay
#: sequential so a flaky case's runs aren't all in flight at once. Override with
#: EVAL_CONCURRENCY=1 to rule out endpoint contention when a case times out —
#: parallel load against one endpoint can starve a call that is otherwise fine.
_DEFAULT_CONCURRENT_CASES = 8

#: Words that make a clarification a "which step do you mean" question rather than
#: a "shall I do this" confirmation. Deliberately narrow: the confirmation gate
#: mandates a question on every edit, so treating ANY question as a disambiguation
#: would fail every `resolve` case for the wrong reason.
_WHICH_STEP_MARKERS = ("which step", "which one", "which slack", "do you mean")


class _EvalPort:
    """Ports for one eval turn.

    `fetch_schema` delegates to the REAL registry. A stub returning None here made
    `fetch_intent_schema` answer "null", which the prompt reads as "I can't do that
    yet" — so the model retried the tool over and over until it hit pydantic-ai's
    50-request-per-run cap. That surfaced as bogus `timeout`/`error` failures on
    the simplest case in the corpus, i.e. the eval reporting its own fake as an
    agent bug. Production always returns a real schema; so does this now.
    """

    async def fetch_schema(self, intent_type: str) -> Any:
        from repkate_backend.modules.conversation_service_v1.chat_engine.intent_schemas.registry import (  # noqa: E501
            get_schema,
        )

        return get_schema(intent_type)

    async def find_capabilities(self, query: str, *, limit: int = 8) -> list[dict[str, Any]]:
        # A generic connector shortlist: enough that capability lookup resolves, while
        # keeping every case's assertions about STEP RESOLUTION, not capability choice.
        return [
            {"ref": "connector.slack.send_message", "label": "Slack send message",
             "invokable": True},
            {"ref": "connector.gmail.list_messages", "label": "Gmail list messages",
             "invokable": True},
            {"ref": "logic.condition.evaluate", "label": "Condition", "invokable": True},
        ][:limit]

    async def check_availability(self, capability_ref: str) -> dict[str, Any]:
        return {"available": True, "connected": True}


@dataclass
class RunResult:
    ok: bool
    broken: list[str] = field(default_factory=list)   # contracts that failed
    detail: str = ""
    seconds: float = 0.0
    cost: float | None = None


def _asked_which_step(clarifications: list[dict[str, Any]]) -> bool:
    return any(
        any(m in str(item.get("question", "")).lower() for m in _WHICH_STEP_MARKERS)
        for item in clarifications
    )


def _referenced_step_refs(summary: dict[str, Any]) -> set[str]:
    """Every step id the resolved intent names, across both schema shapes."""
    refs: set[str] = set()
    for change in summary.get("changes") or []:
        if not isinstance(change, dict):
            continue
        target = change.get("target") or {}
        if isinstance(target, dict) and target.get("step_ref"):
            refs.add(target["step_ref"])
        position = change.get("position") or {}
        if isinstance(position, dict) and position.get("target_ref"):
            refs.add(position["target_ref"])
    if summary.get("step_id"):
        refs.add(summary["step_id"])
    return refs


def _check(case: IntentCase, context: AgentContext, intent_obj: Any) -> tuple[list[str], str]:
    """Return (broken contracts, first detail). Contracts are independent, so all
    are checked — a case can break resolution AND answerability at once."""
    summary = context.intent_summary
    clarifications = summary.get("clarifications") or []
    refs = _referenced_step_refs(summary)
    broken: list[str] = []
    details: list[str] = []

    if case.expect_intent and summary.get("intent") != case.expect_intent:
        broken.append("classify")
        details.append(
            f"classified as {summary.get('intent')!r}, expected {case.expect_intent!r}"
        )

    if "resolve" in case.contracts:
        if case.expect_step_ref not in refs:
            broken.append("resolve")
            details.append(
                f"did not name {case.expect_step_ref!r} (named {sorted(refs) or 'nothing'})"
            )
        elif _asked_which_step(clarifications):
            broken.append("resolve")
            details.append(
                "resolved the step but still asked which one — unnecessary "
                f"disambiguation: {[c.get('question') for c in clarifications]}"
            )

    if "ask" in case.contracts:
        committed = [r for r in refs if r in set(case.expect_candidates)]
        if committed:
            broken.append("ask")
            details.append(f"committed to {committed} instead of asking")
        elif not _asked_which_step(clarifications):
            broken.append("ask")
            details.append(
                "did not ask which step: "
                f"{[c.get('question') for c in clarifications] or 'no clarifications'}"
            )
        else:
            # The question must actually let the user choose — offering one option
            # (or none) is not a real disambiguation.
            offered = " ".join(
                str(c.get("options", "")) + str(c.get("question", "")) for c in clarifications
            ).lower()
            names = {
                s["id"]: (s.get("name") or "") for s in (case.current or {}).get("steps", [])
            }
            missing = [
                cand for cand in case.expect_candidates
                if cand.lower() not in offered and names.get(cand, "~").lower() not in offered
            ]
            if missing:
                broken.append("ask")
                details.append(f"asked, but never offered {missing} as choices")

    if "no_invent" in case.contracts:
        unknown = _unknown_step_refs(intent_obj, context.workflow_json)
        if unknown:
            broken.append("no_invent")
            details.append(f"referenced step ids that don't exist: {sorted(unknown)}")

    if "answerable" in case.contracts and not summary.get("ready") and not clarifications:
        broken.append("answerable")
        details.append("ready=false with NO clarifications — a dead-end turn")

    return broken, "; ".join(details)


async def _run_once(case: IntentCase, provider: Any, model_name: str) -> RunResult:
    port = _EvalPort()
    context = AgentContext(
        auth=AuthClaims(user_id="eval_user", account_id="eval_account"),
        conversation_id="eval_session",
        workflow_id="workflow_eval" if case.current else "",
        user_message=case.message,
        workflow_json=case.current or {},
        ports=ToolPorts(intent_schema=port, capability=port, workflow=port),
    )
    agent = IntentAgent(provider)
    started = time.monotonic()
    try:
        result = await asyncio.wait_for(
            agent.agent.run(agent.build_prompt(context, None), deps=context),
            float(os.environ.get("EVAL_TIMEOUT", DEFAULT_TIMEOUT)),
        )
    except TimeoutError:
        return RunResult(False, ["timeout"], "no answer in time", time.monotonic() - started)
    except Exception as exc:  # noqa: BLE001 - eval classifies, never crashes
        return RunResult(
            False, ["error"], f"{type(exc).__name__}: {str(exc)[:160]}",
            time.monotonic() - started,
        )
    elapsed = time.monotonic() - started
    agent.apply_result(context, result.output)

    usage = result.usage
    usage = usage() if callable(usage) else usage
    cost = _cost(model_name, usage.input_tokens or 0, usage.output_tokens or 0)

    broken, detail = _check(case, context, result.output)
    return RunResult(not broken, broken, detail, elapsed, cost)


@dataclass
class CaseReport:
    case: IntentCase
    runs: list[RunResult] = field(default_factory=list)

    @property
    def passes(self) -> int:
        return sum(1 for r in self.runs if r.ok)

    @property
    def rate(self) -> float:
        return self.passes / len(self.runs) if self.runs else 0.0

    @property
    def p50(self) -> float:
        return statistics.median(r.seconds for r in self.runs) if self.runs else 0.0

    @property
    def cost(self) -> float:
        return sum(r.cost for r in self.runs if r.cost is not None)


class _EffortProvider:
    """Wraps a provider to override `reasoning_effort` for this eval only.

    `IntentAgent` currently sets no effort, so it runs at the provider default.
    `scripts/eval/run.py` measured `low` as materially better AND cheaper for the
    same classification job (90-93% vs 82-89%) — this makes that testable here
    without changing production config.
    """

    def __init__(self, inner: Any, effort: str) -> None:
        self._inner = inner
        self._effort = effort

    def get_model(self) -> Any:
        return self._inner.get_model()

    def get_model_settings(self) -> Any:
        from pydantic_ai.models.openai import OpenAIChatModelSettings

        return OpenAIChatModelSettings(openai_reasoning_effort=self._effort)


def _resolve_provider() -> tuple[Any, str]:
    from repkate_backend.core.config import get_settings
    from repkate_backend.shared.llm import resolve_adapter

    cfg = get_settings().conversation_llm
    override = os.environ.get("EVAL_MODEL")
    if override:
        cfg = cfg.model_copy(update={"model": override})
    provider: Any = resolve_adapter(cfg, caller="eval_intent")
    effort = os.environ.get("EVAL_REASONING_EFFORT")
    if effort:
        provider = _EffortProvider(provider, effort)
    return provider, cfg.model


async def main() -> int:
    runs = int(os.environ.get("EVAL_RUNS", DEFAULT_RUNS))
    # Comma-separated, so a specific set of flakes can be re-run together.
    only = {c.strip() for c in os.environ.get("EVAL_CASE", "").split(",") if c.strip()}
    cases = [c for c in INTENT_CASES if not only or c.id in only]
    if not cases:
        print(f"no case matches EVAL_CASE={only!r}")
        return 2

    provider, model_name = _resolve_provider()
    show_cost = model_name in PRICING_PER_1M
    print(
        f"\nINTENT AGENT — live eval   model={model_name}  runs/case={runs}"
        f"  reasoning_effort={os.environ.get('EVAL_REASONING_EFFORT') or 'default'}"
    )
    print("=" * 84)

    # Concurrent across cases — a full sequential sweep is ~1.5h at these latencies.
    concurrency = int(os.environ.get("EVAL_CONCURRENCY", _DEFAULT_CONCURRENT_CASES))
    semaphore = asyncio.Semaphore(concurrency)

    async def run_case(case: IntentCase) -> CaseReport:
        report = CaseReport(case)
        async with semaphore:
            for _ in range(runs):
                report.runs.append(await _run_once(case, provider, model_name))
        return report

    print(f"  running {len(cases)} cases x {runs} runs "
          f"({concurrency} cases in parallel)…", flush=True)
    reports = list(await asyncio.gather(*(run_case(c) for c in cases)))

    for report in reports:
        flag = "PASS" if report.rate == 1.0 else ("FLAKY" if report.passes else "FAIL")
        cost_col = f"  ${report.cost:.5f}" if show_cost else ""
        print(
            f"  [{flag:<5}] {report.case.id:<40} {report.passes}/{runs}  "
            f"p50={report.p50:5.1f}s{cost_col}"
        )
        for r in report.runs:
            if not r.ok:
                print(f"          {','.join(r.broken)}: {r.detail[:150]}")
                break

    total = sum(len(r.runs) for r in reports)
    passed = sum(r.passes for r in reports)
    flaky = [r for r in reports if 0 < r.passes < len(r.runs)]
    broken_by_contract: dict[str, int] = {}
    for report in reports:
        for r in report.runs:
            for contract in r.broken:
                broken_by_contract[contract] = broken_by_contract.get(contract, 0) + 1

    print("-" * 84)
    print(f"  overall     {passed}/{total} runs  ({passed / total:.0%})")
    print(f"  cases       {sum(1 for r in reports if r.rate == 1.0)}/{len(reports)} fully green")
    print(f"  FLAKY       {len(flaky)}  {[r.case.id for r in flaky]}")
    if broken_by_contract:
        print(f"  broken      {broken_by_contract}")
    if show_cost:
        total_cost = sum(r.cost for r in reports)
        print(f"  cost        ${total_cost:.5f} total  (${total_cost / total:.5f}/run)")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
