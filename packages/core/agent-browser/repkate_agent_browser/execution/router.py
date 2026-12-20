"""Policy-aware routing between deterministic, Stagehand, and browser-use execution."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from pathlib import Path

from repkate_agent_browser.contracts import (
    AgentBrowserGoal,
    AgentBrowserResult,
    AgentSideEffectPolicy,
    AgentUsage,
    BrowserExecutionMode,
    BrowserFailureClass,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
    BrowserStrategyTransition,
)

from .agent import AgentBrowserPort, BrowserTransitionPort
from .engine import ExecutionResult
from .redaction import redact

ScriptedRun = Callable[[], Awaitable[ExecutionResult]]
Clock = Callable[[], str]

#: agent strategies whose diagnostic surfaces must be scrubbed (U8) — an LLM saw
#: the live page, so traces/errors/detail may carry incidentally-scraped PII.
_AGENT_STRATEGIES = frozenset({BrowserStrategy.STAGEHAND, BrowserStrategy.BROWSER_USE})


class BrowserStrategyUnavailable(RuntimeError):
    """The selected runtime image does not ship the required strategy."""


class BrowserExecutionRouter:
    """Serialize control of one browser and apply a closed fallback policy."""

    def __init__(
        self,
        *,
        stagehand: AgentBrowserPort | None = None,
        browser_use: AgentBrowserPort | None = None,
        transitions: BrowserTransitionPort | None = None,
        now: Clock,
    ) -> None:
        self._stagehand = stagehand
        self._browser_use = browser_use
        self._transitions = transitions
        self._now = now
        self._locks: dict[str, asyncio.Lock] = {}
        self._transition_sequence: dict[tuple[str, str], int] = {}

    async def execute(
        self,
        *,
        run_id: str,
        op_id: str,
        session: BrowserSessionHandle,
        policy: BrowserFallbackPolicy,
        goal: AgentBrowserGoal | None,
        scripted: ScriptedRun | None,
        download_dir: Path | None = None,
        workflow_version_id: str = "",
    ) -> AgentBrowserResult:
        lock = self._locks.setdefault(session.provider_session_id, asyncio.Lock())
        async with lock:
            result = await self._execute_locked(
                run_id=run_id,
                op_id=op_id,
                session=session,
                policy=policy,
                goal=goal,
                scripted=scripted,
                download_dir=download_dir,
                workflow_version_id=workflow_version_id,
            )
        # U8: an agent tier ran an LLM over the live page — scrub its DIAGNOSTIC
        # surfaces (detail, trace details) before they cross into logs/events.
        # outputs are the INTENDED extraction and are left untouched.
        if result.strategy in _AGENT_STRATEGIES:
            return _redact_agent_result(result)
        return result

    async def _execute_locked(
        self,
        *,
        run_id: str,
        op_id: str,
        session: BrowserSessionHandle,
        policy: BrowserFallbackPolicy,
        goal: AgentBrowserGoal | None,
        scripted: ScriptedRun | None,
        download_dir: Path | None,
        workflow_version_id: str,
    ) -> AgentBrowserResult:
        if policy.mode in {
            BrowserExecutionMode.STAGEHAND_ONLY,
            BrowserExecutionMode.BROWSER_USE_ONLY,
        }:
            strategy = _agent_strategy(policy.mode)
            return await self._run_agent(
                run_id,
                op_id,
                session,
                policy,
                _require_goal(goal),
                strategy,
                from_strategy=None,
                reason="agent_start",
                download_dir=download_dir,
                workflow_version_id=workflow_version_id,
            )

        if scripted is None:
            raise BrowserStrategyUnavailable("scripted browser execution is not configured")
        await self._transition(run_id, op_id, None, BrowserStrategy.PLAYWRIGHT, "scripted_start")
        scripted_result = await scripted()
        normalized = _from_scripted(scripted_result)
        if (
            scripted_result.status == "completed"
            or policy.mode == BrowserExecutionMode.SCRIPTED_ONLY
        ):
            return normalized
        if not _may_fallback(scripted_result, policy):
            return normalized

        strategy = _fallback_strategy(policy.mode)
        return await self._run_agent(
            run_id,
            op_id,
            session,
            policy,
            _require_goal(goal),
            strategy,
            from_strategy=BrowserStrategy.PLAYWRIGHT,
            reason=str(scripted_result.failure_class or "scripted_failed"),
            download_dir=download_dir,
            workflow_version_id=workflow_version_id,
        )

    async def _run_agent(
        self,
        run_id: str,
        op_id: str,
        session: BrowserSessionHandle,
        policy: BrowserFallbackPolicy,
        goal: AgentBrowserGoal,
        strategy: BrowserStrategy,
        *,
        from_strategy: BrowserStrategy | None,
        reason: str,
        download_dir: Path | None,
        workflow_version_id: str = "",
    ) -> AgentBrowserResult:
        blocked = _blocked_side_effect(goal, policy)
        if blocked is not None:
            return AgentBrowserResult(
                status="needs_attention",
                strategy=strategy,
                failure_class=BrowserFailureClass.SIDE_EFFECT_UNKNOWN,
                detail=blocked,
            )
        adapter = self._adapter(strategy)
        try:
            session.require_strategy(strategy)
        except ValueError as exc:
            raise BrowserStrategyUnavailable(str(exc)) from exc
        await self._transition(
            run_id,
            op_id,
            from_strategy,
            strategy,
            reason,
        )
        try:
            async with asyncio.timeout(policy.max_agent_duration_ms / 1000):
                result = await adapter.execute(
                    session,
                    goal,
                    policy,
                    download_dir=download_dir,
                    workflow_version_id=workflow_version_id,
                    step_id=op_id,
                )
        except TimeoutError:
            # THIS layer's timeout won the race — the adapter never got to kill its
            # own process. Do it here so a hung bridge process can't poison the next
            # command on that run's serialized Node process.
            await self._cancel_adapter_run(adapter, run_id)
            return AgentBrowserResult(
                status="failed",
                strategy=strategy,
                failure_class=BrowserFailureClass.RESOURCE_LIMIT,
                detail="agent browser duration limit exceeded",
            )
        except asyncio.CancelledError:
            # An OUTER cancel (e.g. a router/run-level deadline above us) cancelled
            # adapter.execute() with CancelledError, which the adapter's own
            # TimeoutError-only cleanup never catches. Kill the process, then let
            # the cancellation propagate.
            await self._cancel_adapter_run(adapter, run_id)
            raise
        if result.usage.model_cost_usd > policy.max_model_cost_usd:
            return result.model_copy(
                update={
                    "status": "failed",
                    "failure_class": BrowserFailureClass.RESOURCE_LIMIT,
                    "detail": "agent browser model cost limit exceeded",
                }
            )
        return result

    def _adapter(self, strategy: BrowserStrategy) -> AgentBrowserPort:
        adapter = self._stagehand if strategy == BrowserStrategy.STAGEHAND else self._browser_use
        if adapter is None:
            raise BrowserStrategyUnavailable(f"browser strategy {strategy.value!r} is unavailable")
        return adapter

    @staticmethod
    async def _cancel_adapter_run(adapter: AgentBrowserPort, run_id: str) -> None:
        """Best-effort: kill an adapter's live process for a run (if it has one).

        Not every adapter owns a killable process (the browser-use adapter runs
        in-process), so ``cancel_run`` is optional. Shielded so a cleanup hiccup
        during cancellation/timeout doesn't mask the original outcome.
        """
        cancel = getattr(adapter, "cancel_run", None)
        if cancel is None:
            return
        # Cleanup must never raise over the real error (timeout/cancellation).
        with contextlib.suppress(Exception):
            await asyncio.shield(cancel(run_id))

    async def _transition(
        self,
        run_id: str,
        op_id: str,
        from_strategy: BrowserStrategy | None,
        to_strategy: BrowserStrategy,
        reason: str,
    ) -> None:
        if self._transitions is None:
            return
        key = run_id, op_id
        sequence = self._transition_sequence.get(key, 0)
        self._transition_sequence[key] = sequence + 1
        await self._transitions.append(
            BrowserStrategyTransition(
                run_id=run_id,
                op_id=op_id,
                sequence=sequence,
                from_strategy=from_strategy,
                to_strategy=to_strategy,
                reason=redact(reason),  # U8: reason may echo a failure detail
                ts=self._now(),
            )
        )


def _redact_agent_result(result: AgentBrowserResult) -> AgentBrowserResult:
    """Scrub PII from an agent result's diagnostic surfaces (not its outputs)."""
    scrubbed_trace = tuple(
        entry.model_copy(update={"detail": redact(entry.detail)}) for entry in result.trace
    )
    return result.model_copy(
        update={"detail": redact(result.detail), "trace": scrubbed_trace}
    )


def _from_scripted(result: ExecutionResult) -> AgentBrowserResult:
    return AgentBrowserResult(
        status=result.status,
        strategy=BrowserStrategy.PLAYWRIGHT,
        outputs=result.outputs,
        artifacts=tuple(result.artifacts),
        evidence=tuple(result.evidence),
        failure_class=result.failure_class,
        detail=result.detail,
        usage=AgentUsage(),
    )


def _may_fallback(result: ExecutionResult, policy: BrowserFallbackPolicy) -> bool:
    failure = result.failure_class
    return (
        failure is not None
        and failure in policy.fallback_on
        and failure
        not in {
            BrowserFailureClass.SIDE_EFFECT_UNKNOWN,
            BrowserFailureClass.RESOURCE_LIMIT,
        }
    )


def _blocked_side_effect(goal: AgentBrowserGoal, policy: BrowserFallbackPolicy) -> str | None:
    if not goal.side_effecting:
        return None
    if policy.side_effects == AgentSideEffectPolicy.FORBID:
        return "agent side effects are forbidden by policy"
    if (
        policy.side_effects == AgentSideEffectPolicy.REQUIRE_CONFIRMATION
        and not goal.confirmation_ref
    ):
        return "agent side effect requires a confirmation reference"
    return None


def _require_goal(goal: AgentBrowserGoal | None) -> AgentBrowserGoal:
    if goal is None:
        raise BrowserStrategyUnavailable("agent browser execution requires a goal")
    return goal


def _fallback_strategy(mode: BrowserExecutionMode) -> BrowserStrategy:
    if mode == BrowserExecutionMode.SCRIPTED_THEN_STAGEHAND:
        return BrowserStrategy.STAGEHAND
    if mode == BrowserExecutionMode.SCRIPTED_THEN_BROWSER_USE:
        return BrowserStrategy.BROWSER_USE
    raise BrowserStrategyUnavailable(f"execution mode {mode.value!r} has no fallback")


def _agent_strategy(mode: BrowserExecutionMode) -> BrowserStrategy:
    if mode == BrowserExecutionMode.STAGEHAND_ONLY:
        return BrowserStrategy.STAGEHAND
    if mode == BrowserExecutionMode.BROWSER_USE_ONLY:
        return BrowserStrategy.BROWSER_USE
    raise BrowserStrategyUnavailable(f"execution mode {mode.value!r} is not agent-only")


__all__ = ["BrowserExecutionRouter", "BrowserStrategyUnavailable", "ScriptedRun"]
