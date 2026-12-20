"""Live-model eval of the whole-document authoring flow.

Runs the REAL `WorkflowAuthoringAgent` — production prompt, production guards,
production output validator — against a fake workflow port, so nothing touches a
database while everything the model sees is what ships.

What it measures per case, over N runs (`EVAL_RUNS`, default 3):

  pass rate + variance   a flow that passes 1-in-3 is not passing; single-shot
                         scoring hides exactly that, so every case runs N times
  latency                p50/max wall clock per case
  retries                how often the wall had to correct the model
  failure taxonomy       WHERE it broke, read from the agent's own rejection logs
                         rather than inferred, so each bucket carries the real
                         correction text:
                           schema_reject  — never produced a parseable workflow.v1
                                            (no guard ever got to run)
                           guard_reject   — parsed, but no attempt cleared the wall
                           catalog_reject — cleared the wall, catalog refused
                           expectation    — saved a document that means the wrong
                                            thing (which expectation, named)
                           timeout        — no answer inside EVAL_TIMEOUT
                           error          — anything else

Also reports token usage and $ cost per case and cumulative (reusing
`scripts/eval/run.py`'s `PRICING_PER_1M` table, not a second copy). A run that
never reaches a final result (timeout, retries exhausted) carries no usage data
from pydantic-ai — its cost is reported as unpriced, never faked as $0.

Run:
    EVAL_MODEL=gpt-5-mini EVAL_RUNS=3 uv run python -m eval.authoring.model_eval
    EVAL_CASE=M_insert_and_rewire_consumer uv run python -m eval.authoring.model_eval
    EVAL_CORPUS=parity uv run python -m eval.authoring.model_eval     # AP1-12 parity
    EVAL_CORPUS=catalog uv run python -m eval.authoring.model_eval    # full case catalog
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import AgentRunResultEvent
from scripts.eval.run import PRICING_PER_1M, _cost  # reuse the one pricing table, not a copy
from structlog.testing import capture_logs

from repkate_backend.modules.conversation_service_v1.chat_engine.agents.workflow_authoring_agent import (  # noqa: E501
    WorkflowAuthoringAgent,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.chat_runtime import (
    stream_agent_leg,
)
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims

from .cases import MODEL_CASES, PLAN_PARITY_CASES, ModelCase
from .cases_catalog import CATALOG_CASES

#: EVAL_CORPUS=parity  switches to PLAN_PARITY_CASES — the same scenarios as
#:   scripts/eval/authoring_plan_cases.py (AP1-AP12), for comparing this flow
#:   against the atomic-plan approach on identical cases.
#: EVAL_CORPUS=catalog switches to CATALOG_CASES — one case per authoring-relevant
#:   row in docs/architecture/CHAT_CASES.md (C1-C2, S1-S7, E1-E7, K1/K2/K4/K5).
_CORPORA = {"default": MODEL_CASES, "parity": PLAN_PARITY_CASES, "catalog": CATALOG_CASES}

DEFAULT_RUNS = 3
#: Per-run ceiling. One wedged case must not hold the whole suite; authoring is a
#: single structured-output call, so a healthy run is seconds, not minutes.
DEFAULT_TIMEOUT = 90.0
#: The preflight probe gets a much shorter budget — it exists to fail FAST when the
#: model is unreachable, instead of discovering that once per run across every case.
PREFLIGHT_TIMEOUT = 20.0


# ──────────────────────────────────────────────────────────────────────────
# Fakes — the boundary, so the eval exercises the agent and nothing else
# ──────────────────────────────────────────────────────────────────────────


class _EvalWorkflowPort:
    """Workflow port that validates against the case's declared catalog and captures
    the save, so a run exercises the real agent without touching a database.

    Reaching `validate_workflow` at all means the guards already passed for that
    attempt (the pipeline is `pydantic parse → guards → validate_workflow → save`);
    the failure bucket itself comes from the agent's rejection logs, which can also
    see the case where nothing ever parsed.
    """

    def __init__(self, allowed: list[str]) -> None:
        self._allowed = set(allowed)
        self.validate_calls = 0
        self.saved: dict[str, Any] | None = None

    async def validate_workflow(self, workflow_json: dict[str, Any]) -> list[str]:
        self.validate_calls += 1
        if not self._allowed:
            return []
        errors: list[str] = []
        for step in workflow_json.get("steps") or []:
            ref = step.get("capabilityRef")
            if not ref:
                category, provider, action = (
                    step.get("category"), step.get("provider"), step.get("action"),
                )
                if not (category and provider and action):
                    continue
                ref = f"{category}.{provider}.{action}"
            if ref not in self._allowed:
                errors.append(
                    f"step {step.get('id')!r}: capability {ref!r} is not in the catalog"
                )
        return errors

    async def create_draft(self, *, account_id, user_id, name, config):  # noqa: ANN001
        self.saved = config["workflowJson"]
        return _Saved("workflow_eval", name)

    async def update_config(self, *, account_id, workflow_id, config, status=None):  # noqa: ANN001
        self.saved = config["workflowJson"]
        return _Saved(workflow_id, config["workflowJson"].get("name") or "")

    async def get_workflow(self, workflow_id, account_id, *, caller):  # noqa: ANN001
        return None

    async def list_workflows(self, account_id, **kw):  # noqa: ANN001
        return None


@dataclass
class _Saved:
    id: str
    name: str
    status: str = "draft"


class _EvalCapabilityPort:
    """find_capabilities returns exactly what the case declares available."""

    def __init__(self, allowed: list[str]) -> None:
        self._allowed = allowed

    async def find_capabilities(self, query: str, *, limit: int = 8) -> list[dict[str, Any]]:
        return [{"ref": ref, "label": ref, "invokable": True} for ref in self._allowed[:limit]]

    async def check_availability(self, capability_ref: str) -> dict[str, Any]:
        return {
            "available": capability_ref in self._allowed,
            "connected": capability_ref in self._allowed,
        }

    async def fetch_schema(self, intent_type: str) -> None:
        return None


# ──────────────────────────────────────────────────────────────────────────
# Scoring
# ──────────────────────────────────────────────────────────────────────────


@dataclass
class RunResult:
    ok: bool
    failure: str = ""          # taxonomy bucket
    detail: str = ""
    seconds: float = 0.0
    retries: int = 0
    #: 0 for a run that never produced a final result (timeout, exhausted retries) —
    #: pydantic-ai's exception carries no usage data, so cost is genuinely unknown
    #: there, not zero-cost. Reported as "?" rather than faked as $0.
    input_tokens: int = 0
    output_tokens: int = 0
    #: None when cost can't be priced (model not in PRICING_PER_1M) OR the run
    #: never reached a final result — distinct from a real $0.00.
    cost: float | None = None


def _step_capability_text(step: dict[str, Any]) -> str:
    """Everything that names what a step does, lowercased, for substring checks
    like "does any step mention jsonata" without caring which field it landed in."""
    parts = [
        step.get("capabilityRef") or "", step.get("category") or "",
        step.get("provider") or "", step.get("action") or "",
    ]
    return " ".join(parts).lower()


def _check_expectations(case: ModelCase, document: dict[str, Any]) -> str:
    """Return the first unmet expectation, or "" when the document means the right
    thing. Guards already proved it is well-formed; this is about MEANING."""
    steps = document.get("steps") or []
    ids = [s.get("id") for s in steps]

    missing = case.expect_step_ids - set(ids)
    if missing:
        return f"lost step ids {sorted(missing)}"

    if case.expect_step_count is not None and len(steps) != case.expect_step_count:
        return f"expected {case.expect_step_count} steps, produced {len(steps)}"

    if case.expect_condition and not any(
        s.get("when") is not None or s.get("then") is not None or s.get("else") is not None
        for s in steps
    ):
        return "no condition (`when`/`then`/`else`) anywhere, but the request was conditional"

    if case.expect_single_arm:
        branching = [s for s in steps if s.get("then") is not None or s.get("else") is not None]
        for step in branching:
            if step.get("then") is not None and step.get("else") is not None:
                return (
                    f"step {step.get('id')!r} has BOTH `then` and `else` for an "
                    '"only if" request — the omitted arm should mean "run nothing '
                    'further", not get filled with an invented no-op step'
                )

    if case.expect_wired is not None:
        step_id, param = case.expect_wired
        step = next((s for s in steps if s.get("id") == step_id), None)
        if step is None:
            return f"step {step_id!r} missing, cannot check its wiring"
        raw = json.dumps(step.get("input", {}).get(param))
        if "{{$." not in (raw or ""):
            return f"{step_id}.{param} is not wired to another step (got {raw})"
        if case.expect_wired_from and case.expect_wired_from not in raw:
            return (
                f"{step_id}.{param} should read from a {case.expect_wired_from!r} step, "
                f"got {raw}"
            )

    if case.expect_param_absent is not None:
        _, param = case.expect_param_absent
        for step in steps:
            value = (step.get("input") or {}).get(param)
            if value not in (None, "", {}):
                return (
                    f"invented a deferred value: {step.get('id')}.{param} = {value!r} "
                    "(it should have been left out)"
                )

    if case.expect_no_step_has_param is not None:
        param = case.expect_no_step_has_param
        for step in steps:
            value = (step.get("input") or {}).get(param)
            if value not in (None, "", {}):
                return (
                    f"invented a deferred value: {step.get('id')}.{param} = {value!r} "
                    "(it should have been left out on every step)"
                )

    if case.expect_order is not None:
        before_id, after_id = case.expect_order
        if before_id not in ids or after_id not in ids:
            return f"cannot check order — {before_id!r} or {after_id!r} missing"
        if ids.index(before_id) >= ids.index(after_id):
            return f"{before_id} must come before {after_id} in `steps` (execution order)"

    if case.expect_capability_containing is not None:
        needle = case.expect_capability_containing
        if not any(needle in _step_capability_text(s) for s in steps):
            return f"no step's capability mentions {needle!r} (expected a transform step)"

    if case.expect_schedule_containing is not None:
        # No alias on WorkflowScheduler.cron_expression, so by_alias dumping still
        # uses the field name as-is.
        cron = (document.get("scheduler") or {}).get("cron_expression") or ""
        if not cron:
            return "no scheduler/cron set, but the request asked for one"

    return ""


async def _drain(agent: WorkflowAuthoringAgent, context: AgentContext) -> tuple[int, int]:
    """Drain the leg and return (input_tokens, output_tokens) from the final result.

    `run_stream_events` yields `AgentRunResultEvent` exactly once, holding the whole
    run's `RunResult` — its `.usage()` already aggregates every internal retry inside
    this one call, not just the last attempt.
    """
    in_tok = out_tok = 0
    async for event in stream_agent_leg(agent, context, None):
        if isinstance(event, AgentRunResultEvent):
            # `.usage` is a plain RunUsage attribute in the installed pydantic-ai,
            # verified directly (not assumed) — calling it raises TypeError.
            usage = event.result.usage
            usage = usage() if callable(usage) else usage
            in_tok, out_tok = usage.input_tokens or 0, usage.output_tokens or 0
    return in_tok, out_tok


async def _preflight(provider: Any) -> str:
    """One trivial call to prove the model answers at all.

    Without this, an unreachable endpoint or a bad key is discovered once per run
    for every case — the suite appears to hang instead of reporting the real problem.
    Returns "" when healthy, else the reason.
    """
    from pydantic_ai import Agent

    try:
        await asyncio.wait_for(
            Agent(provider.get_model(), output_type=str).run("reply with: ok"),
            PREFLIGHT_TIMEOUT,
        )
    except TimeoutError:
        return f"model did not respond within {PREFLIGHT_TIMEOUT:.0f}s (network? endpoint?)"
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {str(exc)[:200]}"
    return ""


async def _run_once(case: ModelCase, provider: Any, model_name: str) -> RunResult:
    port = _EvalWorkflowPort(case.catalog)
    capability = _EvalCapabilityPort(case.catalog)
    context = AgentContext(
        auth=AuthClaims(user_id="eval_user", account_id="eval_account"),
        conversation_id="eval_session",
        workflow_id="workflow_eval" if case.current else "",
        user_message=case.message,
        intent_summary=case.intent,
        workflow_json=case.current or {},
        ports=ToolPorts(intent_schema=capability, capability=capability, workflow=port),
    )
    agent = WorkflowAuthoringAgent(provider)

    timeout = float(os.environ.get("EVAL_TIMEOUT", DEFAULT_TIMEOUT))
    started = time.monotonic()
    failed: Exception | None = None
    # The agent logs every rejection it makes; capturing that gives exact attribution
    # AND the correction text the model was shown — far more useful than inferring a
    # bucket from call counts, which cannot see a failure that never got as far as
    # the guards (an output pydantic could not parse at all).
    in_tok = out_tok = 0
    with capture_logs() as logs:
        try:
            in_tok, out_tok = await asyncio.wait_for(_drain(agent, context), timeout)
        except TimeoutError:
            # pydantic-ai's exceptions carry no usage data, so cost is genuinely
            # UNKNOWN here, not $0 — cost stays None throughout this branch.
            return RunResult(
                False, "timeout", f"no answer within {timeout:.0f}s",
                time.monotonic() - started, max(0, port.validate_calls - 1),
            )
        except Exception as exc:  # noqa: BLE001 - the eval classifies, never crashes
            failed = exc
    elapsed = time.monotonic() - started

    guard_hits = [e for e in logs if e.get("event") == "authoring_guard_retry"]
    catalog_hits = [e for e in logs if e.get("event") == "authoring_catalog_retry"]
    retries = len(guard_hits) + len(catalog_hits)

    if failed is not None:
        # Same as the timeout branch: no RunResult, so no usage — cost unknown.
        if "retries" not in str(failed).lower():
            bucket, detail = "error", f"{type(failed).__name__}: {str(failed)[:160]}"
        elif catalog_hits:
            bucket = "catalog_reject"
            detail = str(catalog_hits[-1].get("errors", ""))[:160]
        elif guard_hits:
            bucket = "guard_reject"
            detail = str(guard_hits[-1].get("violation", ""))[:200]
        else:
            # Retries exhausted without a single guard or catalog rejection means the
            # output never parsed as workflow.v1 — a schema problem, not a semantic one.
            bucket = "schema_reject"
            detail = "model never produced a parseable workflow.v1 document"
        return RunResult(False, bucket, detail, elapsed, retries)

    # Only past this point did the run actually complete with a priced RunResult.
    cost = _cost(model_name, in_tok, out_tok)

    if port.saved is None:
        return RunResult(False, "error", "run finished but nothing was saved", elapsed,
                         input_tokens=in_tok, output_tokens=out_tok, cost=cost)

    unmet = _check_expectations(case, port.saved)
    if unmet:
        return RunResult(False, "expectation", unmet, elapsed, retries,
                         input_tokens=in_tok, output_tokens=out_tok, cost=cost)
    return RunResult(True, seconds=elapsed, retries=retries,
                     input_tokens=in_tok, output_tokens=out_tok, cost=cost)


@dataclass
class CaseReport:
    case: ModelCase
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
        """Sum of only the PRICED runs. A run with cost=None (timeout/error, no
        usage data) contributes nothing — reported separately as `unpriced`, never
        silently treated as $0."""
        return sum(r.cost for r in self.runs if r.cost is not None)

    @property
    def unpriced(self) -> int:
        return sum(1 for r in self.runs if not r.ok and r.cost is None)


class _EffortProvider:
    """Overrides `reasoning_effort` for this eval only, to A/B it before touching
    production. `low` measured better+cheaper+faster for the INTENT agent, but
    whole-document JSON generation is a harder task than classification (gpt-4o-mini
    can't emit this schema at all), so it has to be measured here rather than assumed.
    """

    def __init__(self, inner: Any, effort: str) -> None:
        self._inner = inner
        self._effort = effort

    def get_model(self) -> Any:
        return self._inner.get_model()

    def get_model_settings(self) -> Any:
        from pydantic_ai.models.openai import OpenAIChatModelSettings

        existing = self._inner.get_model_settings()
        if isinstance(existing, dict):
            return {**existing, "openai_reasoning_effort": self._effort}
        return OpenAIChatModelSettings(openai_reasoning_effort=self._effort)


def _resolve_provider() -> Any:
    """The production model resolution, reused (EVAL_MODEL overrides just the name)."""
    from repkate_backend.core.config import get_settings
    from repkate_backend.shared.llm import resolve_adapter

    cfg = get_settings().conversation_llm
    override = os.environ.get("EVAL_MODEL")
    if override:
        cfg = cfg.model_copy(update={"model": override})
    provider: Any = resolve_adapter(cfg, caller="eval_authoring")
    effort = os.environ.get("EVAL_REASONING_EFFORT")
    if effort:
        provider = _EffortProvider(provider, effort)
    return provider, cfg.model


async def main() -> int:
    runs = int(os.environ.get("EVAL_RUNS", DEFAULT_RUNS))
    only = os.environ.get("EVAL_CASE")
    corpus_name = os.environ.get("EVAL_CORPUS", "default")
    corpus = _CORPORA.get(corpus_name)
    if corpus is None:
        print(f"unknown EVAL_CORPUS={corpus_name!r}; choose one of {sorted(_CORPORA)}")
        return 2
    cases = [c for c in corpus if not only or c.id == only]
    if not cases:
        print(f"no case matches EVAL_CASE={only!r}")
        return 2

    try:
        provider, model_name = _resolve_provider()
    except Exception as exc:  # noqa: BLE001
        print(f"\nCannot resolve a model: {exc}")
        print("This eval needs a live model. Set the provider key (and optionally")
        print("EVAL_MODEL). For the model-free half, run: uv run python -m "
              "eval.authoring.guards_eval")
        return 2

    print(
        f"\nAUTHORING FLOW — live model eval   model={model_name}  "
        f"runs/case={runs}  corpus={corpus_name}"
        f"  reasoning_effort={os.environ.get('EVAL_REASONING_EFFORT') or 'default'}"
    )
    print("=" * 78)
    print("  preflight…", end=" ", flush=True)
    unhealthy = await _preflight(provider)
    if unhealthy:
        print("FAILED")
        print(f"\n  {unhealthy}")
        print("\n  This eval needs a reachable live model. Check the provider key and")
        print("  network, or set EVAL_MODEL. The model-free half runs regardless:")
        print("      uv run python -m eval.authoring.guards_eval")
        return 2
    print("ok")

    show_cost = model_name in PRICING_PER_1M
    reports: list[CaseReport] = []
    for case in cases:
        report = CaseReport(case)
        for _ in range(runs):
            report.runs.append(await _run_once(case, provider, model_name))
        reports.append(report)

        flag = "PASS" if report.rate == 1.0 else ("FLAKY" if report.passes else "FAIL")
        cost_col = f"  ${report.cost:.5f}" if show_cost else ""
        print(
            f"  [{flag:<5}] {case.id:<44} {report.passes}/{runs}  "
            f"p50={report.p50:5.1f}s{cost_col}"
        )
        for r in report.runs:
            if not r.ok:
                print(f"          {r.failure}: {r.detail}")
                break

    total = sum(len(r.runs) for r in reports)
    passed = sum(r.passes for r in reports)
    flaky = [r for r in reports if 0 < r.passes < len(r.runs)]
    taxonomy: dict[str, int] = {}
    for report in reports:
        for r in report.runs:
            if not r.ok:
                taxonomy[r.failure] = taxonomy.get(r.failure, 0) + 1

    total_cost = sum(r.cost for r in reports)
    total_unpriced = sum(r.unpriced for r in reports)

    print("-" * 78)
    print(f"  overall     {passed}/{total} runs  ({passed / total:.0%})")
    print(f"  cases       {sum(1 for r in reports if r.rate == 1.0)}/{len(reports)} fully green")
    print(f"  FLAKY       {len(flaky)}  {[r.case.id for r in flaky]}")
    retried = sum(r.retries for report in reports for r in report.runs)
    print(f"  wall saves  {retried} retries triggered across all runs")
    if taxonomy:
        print(f"  failures    {taxonomy}")
    if show_cost:
        print(f"  cost        ${total_cost:.5f} total  (${total_cost / total:.5f}/run)"
              + (f"  [{total_unpriced} run(s) unpriced — no usage on failure]"
                 if total_unpriced else ""))
    else:
        print(f"  cost        unknown — {model_name!r} not in PRICING_PER_1M")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
