"""StagehandBridgeAdapter (Node stdio bridge) — process lifecycle and result
mapping, driven against tests/fixtures/fake_bridge.py (a Python stand-in for
the real Node bridge; see docs/architecture/12-stagehand-bridge-v1.md). The
fake speaks the identical NDJSON protocol proven live against real Node +
real npm Stagehand + real OpenAI on 2026-07-12 (see the doc's spike section)
so this test exercises the Python-side logic without needing Node in CI.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest
from repkate_agent_browser.adapters.stagehand_bridge import StagehandBridgeAdapter
from repkate_agent_browser.contracts import (
    AgentBrowserGoal,
    AgentSideEffectPolicy,
    BrowserExecutionMode,
    BrowserFailureClass,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
)

_FAKE_BRIDGE = Path(__file__).parent / "fixtures" / "fake_bridge.py"


def _session(run_id: str = "run_1") -> BrowserSessionHandle:
    return BrowserSessionHandle(
        run_id=run_id,
        provider="playwright",
        provider_session_id=f"playwright:{run_id}",
        cdp_url="ws://127.0.0.1:9222/devtools/browser/fake",
        supported_strategies=(BrowserStrategy.PLAYWRIGHT, BrowserStrategy.STAGEHAND),
    )


def _policy(**overrides: Any) -> BrowserFallbackPolicy:
    return BrowserFallbackPolicy(
        mode=BrowserExecutionMode.STAGEHAND_ONLY,
        allowed_origins=("https://example.test",),
        side_effects=AgentSideEffectPolicy.REQUIRE_CONFIRMATION,
        **overrides,
    )


def _goal(instruction: str, **overrides: Any) -> AgentBrowserGoal:
    return AgentBrowserGoal(instruction=instruction, **overrides)


def _adapter(tmp_path: Path, **overrides: Any) -> StagehandBridgeAdapter:
    fields: dict[str, Any] = {
        "bridge_entrypoint": _FAKE_BRIDGE,
        "model_name": "openai/gpt-4o-mini",
        "model_api_key": "sk-test-not-real",
        "node_executable": sys.executable,
        "cache_root": tmp_path,
        **overrides,
    }
    return StagehandBridgeAdapter(**fields)


def test_execute_maps_extract_action_to_outputs(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        result = await adapter.execute(_session(), _goal("read the heading"), _policy())

        assert result.status == "completed"
        assert result.strategy == BrowserStrategy.STAGEHAND
        assert result.outputs == {"heading": "Example Domain"}
        assert result.usage.input_tokens == 1200
        assert result.usage.output_tokens == 40
        assert len(result.trace) == 3

        await adapter.aclose()

    asyncio.run(scenario())


def test_execute_falls_back_to_message_when_no_extract_action(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        result = await adapter.execute(_session(), _goal("click the button"), _policy())

        assert result.status == "completed"
        assert result.outputs == {"message": "Completed goal: click the button"}

        await adapter.aclose()

    asyncio.run(scenario())


def test_execute_reports_bridge_failure(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        result = await adapter.execute(_session(), _goal("trigger failure"), _policy())

        assert result.status == "failed"
        assert result.failure_class == BrowserFailureClass.UNKNOWN
        assert "simulated bridge failure" in result.detail

        await adapter.aclose()

    asyncio.run(scenario())


def test_malformed_stdout_is_a_typed_failure_not_an_unhandled_exception(tmp_path: Path) -> None:
    """A corrupted/partial write on the bridge's stdout must not escape as a
    raw json.JSONDecodeError — NDJSON framing is untrustworthy after that, so
    it's treated like a broken pipe: a clean failed result, process killed
    and dropped, next execute() on this run starts fresh."""

    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        session = _session()
        result = await adapter.execute(session, _goal("trigger malformed output"), _policy())

        assert result.status == "failed"
        assert result.failure_class == BrowserFailureClass.BROWSER_CRASHED
        assert session.run_id not in adapter._processes  # noqa: SLF001

        recovered = await adapter.execute(session, _goal("read the heading"), _policy())
        assert recovered.status == "completed"

        await adapter.aclose()

    asyncio.run(scenario())


def test_execute_times_out_on_a_hung_bridge(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        policy = _policy(max_agent_duration_ms=1_000)
        session = _session()
        result = await adapter.execute(session, _goal("trigger slow response"), policy)

        assert result.status == "failed"
        assert result.failure_class == BrowserFailureClass.RESOURCE_LIMIT
        assert "timed out" in result.detail

        # Regression check: a hung request must not poison the run. The hung
        # process is killed and dropped from tracking, not left running behind
        # bridge.mjs's own serialized command queue where every later request
        # (including browser.end) would wait behind it forever.
        assert session.run_id not in adapter._processes  # noqa: SLF001

        # The NEXT execute on the same run must succeed against a fresh process.
        recovered = await adapter.execute(session, _goal("read the heading"), _policy())
        assert recovered.status == "completed"
        assert recovered.outputs == {"heading": "Example Domain"}

        await adapter.aclose()

    asyncio.run(scenario())


def test_cancel_run_kills_a_hung_process_directly(tmp_path: Path) -> None:
    """There is no in-protocol cancel message (agent.execute() has no
    AbortSignal hook) — DBOS-side cancellation kills the OS process directly,
    the same mechanism the timeout path already uses. Proven here by racing
    cancel_run against a request that would otherwise hang until timeout."""

    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        session = _session()
        execute_task = asyncio.create_task(
            adapter.execute(session, _goal("trigger slow response"), _policy())
        )
        await asyncio.sleep(0.2)  # let the process spawn and the request land
        assert session.run_id in adapter._processes  # noqa: SLF001

        await adapter.cancel_run(session.run_id)
        assert session.run_id not in adapter._processes  # noqa: SLF001

        result = await execute_task
        assert result.status == "failed"
        assert result.failure_class == BrowserFailureClass.BROWSER_CRASHED

        recovered = await adapter.execute(session, _goal("read the heading"), _policy())
        assert recovered.status == "completed"

        await adapter.aclose()

    asyncio.run(scenario())


def test_execute_requires_a_cdp_url(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        session_without_cdp = BrowserSessionHandle(
            run_id="run_no_cdp",
            provider="playwright",
            provider_session_id="playwright:run_no_cdp",
        )
        with pytest.raises(ValueError, match="exposes no CDP endpoint"):
            await adapter.execute(session_without_cdp, _goal("read the heading"), _policy())

        await adapter.aclose()

    asyncio.run(scenario())


def test_cache_dir_keyed_by_workflow_version_and_step_not_run_id(tmp_path: Path) -> None:
    """Regression test — a run_id-keyed cache_dir is permanently inert since
    every run gets a fresh, empty directory. Must be stable across runs."""

    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        result = await adapter.execute(
            _session(run_id="run_1"),
            _goal("echo request"),
            _policy(),
            workflow_version_id="wfv_abc",
            step_id="step_read_heading",
        )
        assert result.outputs["cache_dir"] == str(
            tmp_path / "wfv_abc" / "step_read_heading" / "cache"
        )
        await adapter.aclose()

    asyncio.run(scenario())


def test_cache_dir_falls_back_to_unscoped_without_workflow_identity(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        result = await adapter.execute(_session(), _goal("echo request"), _policy())
        assert result.outputs["cache_dir"] == str(tmp_path / "_unscoped" / "cache")
        await adapter.aclose()

    asyncio.run(scenario())


def test_variables_and_output_schema_are_threaded_to_the_bridge(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        goal = _goal(
            "echo request",
            variables={"otp": "123456"},
            output_schema={"type": "object", "properties": {"heading": {"type": "string"}}},
        )
        result = await adapter.execute(_session(), goal, _policy())
        assert result.outputs["variables"] == {"otp": "123456"}
        assert result.outputs["output_schema"] == {
            "type": "object",
            "properties": {"heading": {"type": "string"}},
        }
        await adapter.aclose()

    asyncio.run(scenario())


def test_same_run_reuses_one_process_across_calls(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter = _adapter(tmp_path)
        session = _session()

        first = await adapter.execute(session, _goal("read the heading"), _policy())
        second = await adapter.execute(session, _goal("click the button"), _policy())

        assert first.status == "completed"
        assert second.status == "completed"
        assert len(adapter._processes) == 1  # noqa: SLF001 - white-box lifecycle check

        await adapter.aclose_run(session.run_id)
        assert session.run_id not in adapter._processes  # noqa: SLF001

    asyncio.run(scenario())
