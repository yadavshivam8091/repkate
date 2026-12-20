"""Switchable browser execution contracts, routing, and optional adapters."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import pytest
from pydantic import SecretStr
from repkate_agent_browser.adapters._shared import (
    allowed_origin_set,
    origin_of,
    require_allowed_url,
)
from repkate_agent_browser.adapters.browser_use import BrowserUseExecutionAdapter
from repkate_agent_browser.adapters.stagehand import (
    StagehandExecutionAdapter,
    StagehandLocalSessionProvider,
)
from repkate_agent_browser.contracts import (
    AgentBrowserGoal,
    AgentBrowserResult,
    AgentSideEffectPolicy,
    BrowserEnvironment,
    BrowserExecutionMode,
    BrowserFailureClass,
    BrowserFallbackPolicy,
    BrowserLaunchOptions,
    BrowserSessionHandle,
    BrowserSessionRequest,
    BrowserStrategy,
)
from repkate_agent_browser.execution import (
    BrowserExecutionRouter,
    BrowserStrategyUnavailable,
    BrowserTransitionJournal,
    ExecutionResult,
)
from repkate_agent_browser.execution.adapters import PlaywrightCdpAutomationFactory


def _policy(mode: BrowserExecutionMode) -> BrowserFallbackPolicy:
    return BrowserFallbackPolicy(
        mode=mode,
        allowed_origins=("https://portal.test",),
    )


def _goal(*, side_effecting: bool = False) -> AgentBrowserGoal:
    return AgentBrowserGoal(
        instruction="Read the status",
        start_url="https://portal.test/status",
        side_effecting=side_effecting,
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


class _Agent:
    def __init__(self, strategy: BrowserStrategy) -> None:
        self.strategy = strategy
        self.calls = 0

    async def execute(
        self, session: Any, goal: Any, policy: Any, download_dir: Any = None, **_kwargs: Any
    ) -> AgentBrowserResult:
        self.calls += 1
        return AgentBrowserResult(status="completed", strategy=self.strategy, outputs={"ok": True})


def test_router_falls_back_once_and_journals_transition(tmp_path: Path) -> None:
    async def scenario() -> None:
        stagehand = _Agent(BrowserStrategy.STAGEHAND)
        journal = BrowserTransitionJournal(tmp_path / "transitions.jsonl")
        router = BrowserExecutionRouter(stagehand=stagehand, transitions=journal, now=lambda: "t")

        async def scripted() -> ExecutionResult:
            return ExecutionResult(
                status="needs_attention",
                failure_class=BrowserFailureClass.SELECTOR_DRIFT,
            )

        result = await router.execute(
            run_id="run_1",
            op_id="op_1",
            session=_hybrid_session(),
            policy=_policy(BrowserExecutionMode.SCRIPTED_THEN_STAGEHAND),
            goal=_goal(),
            scripted=scripted,
        )
        assert result.strategy == BrowserStrategy.STAGEHAND
        assert stagehand.calls == 1
        transitions = journal.replay()
        assert [(value.from_strategy, value.to_strategy) for value in transitions] == [
            (None, BrowserStrategy.PLAYWRIGHT),
            (BrowserStrategy.PLAYWRIGHT, BrowserStrategy.STAGEHAND),
        ]

    asyncio.run(scenario())


def test_router_never_falls_back_after_unknown_side_effect() -> None:
    async def scenario() -> None:
        stagehand = _Agent(BrowserStrategy.STAGEHAND)
        router = BrowserExecutionRouter(stagehand=stagehand, now=lambda: "t")

        async def scripted() -> ExecutionResult:
            return ExecutionResult(
                status="needs_attention",
                failure_class=BrowserFailureClass.SIDE_EFFECT_UNKNOWN,
            )

        result = await router.execute(
            run_id="run_1",
            op_id="op_1",
            session=_hybrid_session(),
            policy=_policy(BrowserExecutionMode.SCRIPTED_THEN_STAGEHAND),
            goal=_goal(),
            scripted=scripted,
        )
        assert result.failure_class == BrowserFailureClass.SIDE_EFFECT_UNKNOWN
        assert stagehand.calls == 0

    asyncio.run(scenario())


def test_router_requires_confirmation_and_supported_strategy() -> None:
    async def scenario() -> None:
        agent = _Agent(BrowserStrategy.BROWSER_USE)
        router = BrowserExecutionRouter(browser_use=agent, now=lambda: "t")
        result = await router.execute(
            run_id="run_1",
            op_id="op_1",
            session=_hybrid_session(),
            policy=_policy(BrowserExecutionMode.BROWSER_USE_ONLY),
            goal=_goal(side_effecting=True),
            scripted=None,
        )
        assert result.status == "needs_attention"
        assert agent.calls == 0

        deterministic = _hybrid_session().model_copy(
            update={"supported_strategies": (BrowserStrategy.PLAYWRIGHT,)}
        )
        with pytest.raises(BrowserStrategyUnavailable, match="does not support"):
            await router.execute(
                run_id="run_1",
                op_id="op_2",
                session=deterministic,
                policy=_policy(BrowserExecutionMode.BROWSER_USE_ONLY).model_copy(
                    update={"side_effects": AgentSideEffectPolicy.PREAUTHORIZED}
                ),
                goal=_goal(),
                scripted=None,
            )

    asyncio.run(scenario())


class _Sessions:
    def __init__(self) -> None:
        self.ended: list[str] = []
        self.last_start_kwargs: dict[str, Any] = {}

    async def start(self, **kwargs: Any) -> dict[str, Any]:
        self.last_start_kwargs = kwargs
        return {"data": {"sessionId": "sh_1", "cdpUrl": "ws://127.0.0.1:9222/secret"}}

    async def end(self, *, id: str) -> None:
        self.ended.append(id)

    async def navigate(self, **kwargs: Any) -> None:
        return None

    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        return {"data": {"result": {"success": True, "outputs": {"status": "filed"}}}}


class _StagehandClient:
    def __init__(self) -> None:
        self.sessions = _Sessions()
        self.closed = False

    async def close(self) -> None:
        self.closed = True


def test_stagehand_provider_and_adapter_share_one_session(tmp_path: Path) -> None:
    async def scenario() -> None:
        client = _StagehandClient()

        async def factory() -> _StagehandClient:
            return client

        provider = StagehandLocalSessionProvider(model_name="openai/test", client_factory=factory)
        run_session = await provider.prepare(
            BrowserSessionRequest(
                run_id="run_1",
                profile_dir=tmp_path / "profile",
                environment=BrowserEnvironment(),
            )
        )
        handle = provider.session_handle(run_session)
        assert handle.stagehand_session_id == "sh_1"
        assert handle.require_cdp_url().startswith("ws://127.0.0.1")

        adapter = StagehandExecutionAdapter(resolver=provider, model_name="openai/test")
        result = await adapter.execute(
            handle, _goal(), _policy(BrowserExecutionMode.STAGEHAND_ONLY)
        )
        assert result.outputs == {"status": "filed"}
        await provider.close(run_session)
        assert client.sessions.ended == ["sh_1"]
        assert client.closed is True

    asyncio.run(scenario())


def test_stagehand_local_session_wires_downloads_dir_into_launch_options(
    tmp_path: Path,
) -> None:
    """Without this, a file Stagehand's own agent downloads lands wherever the
    Stagehand server defaults to — invisible to evidence/artifact capture.
    downloadsPath/acceptDownloads are REAL fields on BrowserLaunchOptions per
    the Stagehand client's own OpenAPI-generated types (verified, not guessed)."""

    async def scenario() -> None:
        client = _StagehandClient()

        async def factory() -> _StagehandClient:
            return client

        provider = StagehandLocalSessionProvider(model_name="openai/test", client_factory=factory)
        await provider.prepare(
            BrowserSessionRequest(
                run_id="run_1",
                profile_dir=tmp_path / "profile",
                environment=BrowserEnvironment(),
                launch_options=BrowserLaunchOptions(downloads_dir=tmp_path / "out"),
            )
        )
        launch_options = client.sessions.last_start_kwargs["browser"]["launchOptions"]
        assert launch_options["downloadsPath"] == str(tmp_path / "out")
        assert launch_options["acceptDownloads"] is True

    asyncio.run(scenario())


def test_stagehand_local_session_omits_downloads_dir_when_absent(tmp_path: Path) -> None:
    async def scenario() -> None:
        client = _StagehandClient()

        async def factory() -> _StagehandClient:
            return client

        provider = StagehandLocalSessionProvider(model_name="openai/test", client_factory=factory)
        await provider.prepare(
            BrowserSessionRequest(
                run_id="run_1",
                profile_dir=tmp_path / "profile",
                environment=BrowserEnvironment(),
            )
        )
        launch_options = client.sessions.last_start_kwargs["browser"]["launchOptions"]
        assert "downloadsPath" not in launch_options
        assert "acceptDownloads" not in launch_options

    asyncio.run(scenario())


class _History:
    def is_successful(self) -> bool:
        return True

    def final_result(self) -> str:
        return '{"status":"ok"}'

    def urls(self) -> list[str]:
        return ["https://portal.test/result"]

    def errors(self) -> list[str]:
        return []


class _BrowserUseAgent:
    async def run(self, *, max_steps: int) -> _History:
        assert max_steps == 20
        return _History()


class _MalformedHistory:
    def final_result(self) -> str:
        return '{"status":"unverified"}'


class _MalformedBrowserUseAgent:
    async def run(self, *, max_steps: int) -> _MalformedHistory:
        return _MalformedHistory()


def test_browser_use_adapter_normalizes_history() -> None:
    async def scenario() -> None:
        adapter = BrowserUseExecutionAdapter(
            agent_factory=lambda session, goal, policy, download_dir: _BrowserUseAgent()
        )
        result = await adapter.execute(
            _hybrid_session(), _goal(), _policy(BrowserExecutionMode.BROWSER_USE_ONLY)
        )
        assert result.outputs == {"status": "ok"}
        assert result.trace[0].url_origin == "https://portal.test"

    asyncio.run(scenario())


def test_browser_use_adapter_fails_closed_without_success_status() -> None:
    async def scenario() -> None:
        adapter = BrowserUseExecutionAdapter(
            agent_factory=lambda session, goal, policy, download_dir: _MalformedBrowserUseAgent()
        )
        result = await adapter.execute(
            _hybrid_session(), _goal(), _policy(BrowserExecutionMode.BROWSER_USE_ONLY)
        )

        assert result.status == "failed"
        assert result.failure_class == BrowserFailureClass.UNKNOWN
        assert "no explicit success status" in result.detail

    asyncio.run(scenario())


def test_browser_use_adapter_fails_closed_on_invalid_output_schema() -> None:
    async def scenario() -> None:
        adapter = BrowserUseExecutionAdapter(
            agent_factory=lambda session, goal, policy, download_dir: _BrowserUseAgent()
        )
        goal = _goal().model_copy(
            update={
                "output_schema": {
                    "type": "object",
                    "properties": {"status": {"type": "integer"}},
                    "required": ["status"],
                }
            }
        )
        result = await adapter.execute(
            _hybrid_session(), goal, _policy(BrowserExecutionMode.BROWSER_USE_ONLY)
        )

        assert result.status == "failed"
        assert "output_schema" in result.detail

    asyncio.run(scenario())


def test_browser_use_wires_download_dir_and_output_schema(tmp_path: Path) -> None:
    """Real _build_agent path (no agent_factory override): downloads_path and
    extraction_schema must reach the actual browser_use constructors, or an
    agent-downloaded file lands in an unmanaged OS temp dir invisible to our
    evidence pipeline, and a workflow's requested output shape is ignored."""

    captured: dict[str, Any] = {}

    class _FakeBrowserSession:
        def __init__(self, **kwargs: Any) -> None:
            captured["session_kwargs"] = kwargs

    class _FakeAgent:
        def __init__(self, **kwargs: Any) -> None:
            captured["agent_kwargs"] = kwargs

        async def run(self, *, max_steps: int) -> _History:
            return _History()

    fake_module = SimpleNamespace(BrowserSession=_FakeBrowserSession, Agent=_FakeAgent)

    async def scenario() -> None:
        adapter = BrowserUseExecutionAdapter(llm=object(), telemetry_enabled=True)
        with mock.patch(
            "repkate_agent_browser.adapters.browser_use.execution.importlib.import_module",
            return_value=fake_module,
        ):
            goal = AgentBrowserGoal(
                instruction="extract the total",
                start_url="https://portal.test/status",
                output_schema={"type": "object", "properties": {"total": {"type": "number"}}},
            )
            result = await adapter.execute(
                _hybrid_session(),
                goal,
                _policy(BrowserExecutionMode.BROWSER_USE_ONLY),
                download_dir=tmp_path / "out",
            )
        assert result.outputs == {"status": "ok"}
        assert captured["session_kwargs"]["downloads_path"] == str(tmp_path / "out")
        assert captured["agent_kwargs"]["extraction_schema"] == goal.output_schema

    asyncio.run(scenario())


def test_origin_helpers_preserve_scheme_and_port() -> None:
    # Dropping scheme/port would widen the allowlist: :8443 must not pass as :443,
    # and an http:// downgrade must not pass an https:// allowlist.
    assert origin_of("https://host.test:8443/a?b=c") == "https://host.test:8443"
    assert origin_of("HTTPS://Host.Test/x") == "https://host.test"
    assert origin_of("mailto:x@y.z") is None
    assert allowed_origin_set(("https://a.test", "http://b.test:81", "junk")) == {
        "https://a.test",
        "http://b.test:81",
    }
    require_allowed_url("https://a.test/deep/path", ("https://a.test",))  # exact origin ok
    with pytest.raises(ValueError, match="not allowed"):
        require_allowed_url("http://a.test/x", ("https://a.test",))  # scheme downgrade
    with pytest.raises(ValueError, match="not allowed"):
        require_allowed_url("https://a.test:8443/x", ("https://a.test",))  # other port


def test_browser_use_allowed_domains_are_full_origins_not_bare_hostnames() -> None:
    """browser-use enforces allowed_domains on every navigation; passing bare
    hostnames would drop scheme+port and widen that continuous firewall."""

    captured: dict[str, Any] = {}

    class _FakeBrowserSession:
        def __init__(self, **kwargs: Any) -> None:
            captured["session_kwargs"] = kwargs

    class _FakeAgent:
        def __init__(self, **kwargs: Any) -> None:
            pass

        async def run(self, *, max_steps: int) -> _History:
            return _History()

    fake_module = SimpleNamespace(BrowserSession=_FakeBrowserSession, Agent=_FakeAgent)
    policy = BrowserFallbackPolicy(
        mode=BrowserExecutionMode.BROWSER_USE_ONLY,
        allowed_origins=("https://portal.test:8443", "https://services.gst.gov.in"),
    )

    async def scenario() -> None:
        adapter = BrowserUseExecutionAdapter(llm=object(), telemetry_enabled=True)
        with mock.patch(
            "repkate_agent_browser.adapters.browser_use.execution.importlib.import_module",
            return_value=fake_module,
        ):
            await adapter.execute(
                _hybrid_session(),
                AgentBrowserGoal(instruction="go", start_url="https://portal.test:8443/x"),
                policy,
            )
        assert captured["session_kwargs"]["allowed_domains"] == [
            "https://portal.test:8443",
            "https://services.gst.gov.in",
        ]

    asyncio.run(scenario())


def test_browser_use_omits_download_dir_and_schema_when_absent() -> None:
    """No download_dir / no output_schema -> the kwargs are simply not passed
    (browser-use's own tempdir default and no extraction constraint apply)."""

    captured: dict[str, Any] = {}

    class _FakeBrowserSession:
        def __init__(self, **kwargs: Any) -> None:
            captured["session_kwargs"] = kwargs

    class _FakeAgent:
        def __init__(self, **kwargs: Any) -> None:
            captured["agent_kwargs"] = kwargs

        async def run(self, *, max_steps: int) -> _History:
            return _History()

    fake_module = SimpleNamespace(BrowserSession=_FakeBrowserSession, Agent=_FakeAgent)

    async def scenario() -> None:
        adapter = BrowserUseExecutionAdapter(llm=object())
        with mock.patch(
            "repkate_agent_browser.adapters.browser_use.execution.importlib.import_module",
            return_value=fake_module,
        ):
            await adapter.execute(
                _hybrid_session(), _goal(), _policy(BrowserExecutionMode.BROWSER_USE_ONLY)
            )
        assert "downloads_path" not in captured["session_kwargs"]
        assert "extraction_schema" not in captured["agent_kwargs"]

    asyncio.run(scenario())


class _CdpContext:
    def __init__(self) -> None:
        self.pages = [object()]


class _CdpBrowser:
    def __init__(self) -> None:
        self.contexts = [_CdpContext()]


class _Chromium:
    async def connect_over_cdp(self, url: str) -> _CdpBrowser:
        assert "secret" in url
        return _CdpBrowser()


class _Playwright:
    def __init__(self) -> None:
        self.chromium = _Chromium()

    async def stop(self) -> None:
        return None


def test_cdp_factory_attaches_without_exposing_url(tmp_path: Path) -> None:
    async def scenario() -> None:
        async def starter() -> _Playwright:
            return _Playwright()

        attachment = await PlaywrightCdpAutomationFactory(starter=starter).attach(
            _hybrid_session(), download_dir=tmp_path, max_download_bytes=100
        )
        assert attachment.automation is not None
        assert "secret" not in str(_hybrid_session())
        await attachment.aclose()

    asyncio.run(scenario())
