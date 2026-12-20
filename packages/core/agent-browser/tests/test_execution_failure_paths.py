"""U12 failure-path guarantees for the router (fakes, no live browser).

Complements test_execution_router.py (which covers the happy fallback, the
no-double-submit rule, confirmation, and session sharing). Here we pin the
behaviour that must hold when an agent tier misbehaves: budgets fail closed,
cancellation is never swallowed, a model outage surfaces (never a false
success), HITL takeover is surfaced, and the deterministic session survives a
switch so a later scripted op still runs on Playwright.

Live-only items (real browser crash mid-CDP, container restart, real-portal
canaries) are deferred — see docs/BROWSER_EXECUTION.md §16 U12.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr
from repkate_agent_browser.contracts import (
    AgentBrowserGoal,
    AgentBrowserResult,
    AgentUsage,
    BrowserExecutionMode,
    BrowserFailureClass,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
)
from repkate_agent_browser.execution import (
    BrowserExecutionRouter,
    BrowserTransitionJournal,
    ExecutionResult,
)


def _policy(
    mode: BrowserExecutionMode,
    *,
    max_agent_duration_ms: int = 180_000,
    max_model_cost_usd: float = 0.25,
) -> BrowserFallbackPolicy:
    return BrowserFallbackPolicy(
        mode=mode,
        allowed_origins=("https://portal.test",),
        max_agent_duration_ms=max_agent_duration_ms,
        max_model_cost_usd=max_model_cost_usd,
    )


def _goal() -> AgentBrowserGoal:
    return AgentBrowserGoal(
        instruction="Read the status",
        start_url="https://portal.test/status",
    )


def _hybrid_session() -> BrowserSessionHandle:
    return BrowserSessionHandle(
        run_id="run_1",
        provider="stagehand-local",
        provider_session_id="stagehand:run_1",
        cdp_url=SecretStr("ws://127.0.0.1:9222/devtools/browser/secret"),
        supported_strategies=(
            BrowserStrategy.PLAYWRIGHT,
            BrowserStrategy.STAGEHAND,
            BrowserStrategy.BROWSER_USE,
        ),
    )


class _SlowAgent:
    """Never returns before the policy's duration budget elapses."""

    def __init__(self) -> None:
        self.calls = 0

    async def execute(
        self, session: Any, goal: Any, policy: Any, download_dir: Any = None, **_kwargs: Any
    ) -> AgentBrowserResult:
        self.calls += 1
        await asyncio.sleep(60)
        raise AssertionError("slow agent must be cut off by the duration budget")


class _CostlyAgent:
    async def execute(
        self, session: Any, goal: Any, policy: Any, download_dir: Any = None, **_kwargs: Any
    ) -> AgentBrowserResult:
        return AgentBrowserResult(
            status="completed",
            strategy=BrowserStrategy.STAGEHAND,
            outputs={"ok": True},
            usage=AgentUsage(model_cost_usd=99.0),
        )


class _OutageAgent:
    """A model outage: the adapter raises rather than returning a result."""

    async def execute(
        self, session: Any, goal: Any, policy: Any, download_dir: Any = None, **_kwargs: Any
    ) -> AgentBrowserResult:
        raise RuntimeError("model endpoint 503")


class _CancelAgent:
    async def execute(
        self, session: Any, goal: Any, policy: Any, download_dir: Any = None, **_kwargs: Any
    ) -> AgentBrowserResult:
        raise asyncio.CancelledError


class _TakeoverAgent:
    """The agent gives up and asks for a human (HITL takeover)."""

    async def execute(
        self, session: Any, goal: Any, policy: Any, download_dir: Any = None, **_kwargs: Any
    ) -> AgentBrowserResult:
        return AgentBrowserResult(
            status="needs_attention",
            strategy=BrowserStrategy.STAGEHAND,
            failure_class=BrowserFailureClass.UNKNOWN,
            detail="captcha — human takeover required",
        )


class _RecordingAgent:
    def __init__(self) -> None:
        self.calls = 0

    async def execute(
        self, session: Any, goal: Any, policy: Any, download_dir: Any = None, **_kwargs: Any
    ) -> AgentBrowserResult:
        self.calls += 1
        return AgentBrowserResult(
            status="completed", strategy=BrowserStrategy.STAGEHAND, outputs={"ok": True}
        )


def test_agent_duration_budget_fails_closed_as_resource_limit() -> None:
    async def scenario() -> None:
        agent = _SlowAgent()
        router = BrowserExecutionRouter(stagehand=agent, now=lambda: "t")
        result = await router.execute(
            run_id="run_1",
            op_id="op_1",
            session=_hybrid_session(),
            policy=_policy(BrowserExecutionMode.STAGEHAND_ONLY, max_agent_duration_ms=1_000),
            goal=_goal(),
            scripted=None,
        )
        assert result.status == "failed"
        assert result.failure_class == BrowserFailureClass.RESOURCE_LIMIT
        assert agent.calls == 1

    asyncio.run(scenario())


def test_agent_cost_budget_fails_closed_as_resource_limit() -> None:
    async def scenario() -> None:
        router = BrowserExecutionRouter(stagehand=_CostlyAgent(), now=lambda: "t")
        result = await router.execute(
            run_id="run_1",
            op_id="op_1",
            session=_hybrid_session(),
            policy=_policy(BrowserExecutionMode.STAGEHAND_ONLY),
            goal=_goal(),
            scripted=None,
        )
        assert result.status == "failed"
        assert result.failure_class == BrowserFailureClass.RESOURCE_LIMIT

    asyncio.run(scenario())


def test_model_outage_surfaces_and_is_not_a_false_success() -> None:
    async def scenario() -> None:
        router = BrowserExecutionRouter(stagehand=_OutageAgent(), now=lambda: "t")
        with pytest.raises(RuntimeError, match="503"):
            await router.execute(
                run_id="run_1",
                op_id="op_1",
                session=_hybrid_session(),
                policy=_policy(BrowserExecutionMode.STAGEHAND_ONLY),
                goal=_goal(),
                scripted=None,
            )

    asyncio.run(scenario())


def test_cancellation_propagates_and_is_never_swallowed() -> None:
    async def scenario() -> None:
        router = BrowserExecutionRouter(stagehand=_CancelAgent(), now=lambda: "t")
        with pytest.raises(asyncio.CancelledError):
            await router.execute(
                run_id="run_1",
                op_id="op_1",
                session=_hybrid_session(),
                policy=_policy(BrowserExecutionMode.STAGEHAND_ONLY),
                goal=_goal(),
                scripted=None,
            )

    asyncio.run(scenario())


def test_hitl_takeover_is_surfaced_not_reported_complete() -> None:
    async def scenario() -> None:
        router = BrowserExecutionRouter(stagehand=_TakeoverAgent(), now=lambda: "t")
        result = await router.execute(
            run_id="run_1",
            op_id="op_1",
            session=_hybrid_session(),
            policy=_policy(BrowserExecutionMode.STAGEHAND_ONLY),
            goal=_goal(),
            scripted=None,
        )
        assert result.status == "needs_attention"
        # U8: the detail is scrubbed but the takeover signal survives.
        assert "human takeover" in result.detail

    asyncio.run(scenario())


def test_scripted_resource_limit_does_not_fall_back_to_agent() -> None:
    async def scenario() -> None:
        agent = _RecordingAgent()
        router = BrowserExecutionRouter(stagehand=agent, now=lambda: "t")

        async def scripted() -> ExecutionResult:
            # a deterministic budget overrun must NOT hand the page to an agent
            return ExecutionResult(
                status="failed", failure_class=BrowserFailureClass.RESOURCE_LIMIT
            )

        result = await router.execute(
            run_id="run_1",
            op_id="op_1",
            session=_hybrid_session(),
            policy=_policy(BrowserExecutionMode.SCRIPTED_THEN_STAGEHAND),
            goal=_goal(),
            scripted=scripted,
        )
        assert result.strategy == BrowserStrategy.PLAYWRIGHT
        assert agent.calls == 0

    asyncio.run(scenario())


def test_session_survives_switch_so_later_op_runs_scripted_on_playwright(
    tmp_path: Path,
) -> None:
    """op_1 falls back to the agent; op_2 on the SAME session runs scripted and
    returns to Playwright — the deterministic session is not consumed by the
    switch, and both ops journal their transitions."""

    async def scenario() -> None:
        agent = _RecordingAgent()
        journal = BrowserTransitionJournal(tmp_path / "transitions.jsonl")
        router = BrowserExecutionRouter(stagehand=agent, transitions=journal, now=lambda: "t")
        session = _hybrid_session()

        async def scripted_fails() -> ExecutionResult:
            return ExecutionResult(
                status="needs_attention", failure_class=BrowserFailureClass.SELECTOR_DRIFT
            )

        async def scripted_ok() -> ExecutionResult:
            return ExecutionResult(status="completed", outputs={"done": True})

        first = await router.execute(
            run_id="run_1",
            op_id="op_1",
            session=session,
            policy=_policy(BrowserExecutionMode.SCRIPTED_THEN_STAGEHAND),
            goal=_goal(),
            scripted=scripted_fails,
        )
        assert first.strategy == BrowserStrategy.STAGEHAND

        second = await router.execute(
            run_id="run_1",
            op_id="op_2",
            session=session,
            policy=_policy(BrowserExecutionMode.SCRIPTED_ONLY),
            goal=None,
            scripted=scripted_ok,
        )
        assert second.strategy == BrowserStrategy.PLAYWRIGHT
        assert second.outputs == {"done": True}

        transitions = journal.replay()
        by_op = {(value.op_id, value.sequence): value.to_strategy for value in transitions}
        assert by_op[("op_1", 0)] == BrowserStrategy.PLAYWRIGHT
        assert by_op[("op_1", 1)] == BrowserStrategy.STAGEHAND
        assert by_op[("op_2", 0)] == BrowserStrategy.PLAYWRIGHT

    asyncio.run(scenario())
