"""Direct Playwright, session coordination, and KasmVNC boundary tests."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr
from repkate_agent_browser.contracts import (
    BrowserEnvironment,
    BrowserGateRequest,
    BrowserSessionRequest,
    BrowserTakeoverGrant,
    BrowserViewport,
    LiveViewSession,
)
from repkate_agent_browser.execution import BrowserSessionManager
from repkate_agent_browser.execution.adapters import (
    KasmVncConfig,
    KasmVncLiveViewAdapter,
    LocalPlaywrightSessionProvider,
)


class _FakePage:
    def __init__(self, url: str = "about:blank") -> None:
        self.url = url


class _FakeContext:
    def __init__(self, page: _FakePage | None = None) -> None:
        self.pages = [] if page is None else [page]
        self.closed = False

    async def new_page(self) -> _FakePage:
        page = _FakePage()
        self.pages.append(page)
        return page

    async def close(self) -> None:
        self.closed = True


class _FakeChromium:
    def __init__(self, contexts: list[_FakeContext]) -> None:
        self._contexts = contexts
        self.launches: list[dict[str, Any]] = []

    async def launch_persistent_context(
        self,
        *,
        user_data_dir: str,
        **kwargs: Any,
    ) -> _FakeContext:
        self.launches.append({"user_data_dir": user_data_dir, **kwargs})
        return self._contexts.pop(0)


class _FakePlaywright:
    def __init__(self, chromium: _FakeChromium) -> None:
        self.chromium = chromium
        self.stopped = False

    async def stop(self) -> None:
        self.stopped = True


class _PlaywrightFactory:
    def __init__(self, contexts: list[_FakeContext]) -> None:
        self.chromium = _FakeChromium(contexts)
        self.instances: list[_FakePlaywright] = []

    async def __call__(self) -> _FakePlaywright:
        playwright = _FakePlaywright(self.chromium)
        self.instances.append(playwright)
        return playwright


class _RecordingLiveView:
    def __init__(self) -> None:
        self.started: list[str] = []
        self.grants: list[BrowserTakeoverGrant] = []
        self.stops = 0

    async def check(self) -> None:
        return None

    async def start(self, *, run_id: str) -> LiveViewSession:
        self.started.append(run_id)
        return LiveViewSession(provider="fake", display=":1", url="https://view.test")

    async def grant_takeover(self, grant: BrowserTakeoverGrant) -> LiveViewSession:
        self.grants.append(grant)
        return LiveViewSession(
            provider="fake",
            display=":1",
            url="https://view.test",
            interactive=True,
        )

    async def stop(self) -> None:
        self.stops += 1


def _request(tmp_path: Path) -> BrowserSessionRequest:
    return BrowserSessionRequest(
        run_id="run_1",
        profile_ref="profile_ref:gst",
        profile_dir=tmp_path / "profile",
        environment=BrowserEnvironment(
            headless=False,
            viewport=BrowserViewport(width=1440, height=900),
            locale="en-IN",
            timezone_id="Asia/Kolkata",
        ),
    )


def _gate() -> BrowserGateRequest:
    return BrowserGateRequest.model_validate(
        {
            "run_id": "run_1",
            "gate_id": "login.otp",
            "interaction_key": "run_1:login.otp",
            "gate_kind": "otp",
            "timeout_seconds": 60,
        }
    )


def _grant() -> BrowserTakeoverGrant:
    return BrowserTakeoverGrant.model_validate(
        {"run_id": "run_1", "gate_id": "login.otp", "ttl_seconds": 120}
    )


def test_local_playwright_launch_hibernate_resume_and_close(tmp_path: Path) -> None:
    async def scenario() -> None:
        first_context = _FakeContext(_FakePage("https://portal.test/start"))
        second_context = _FakeContext(_FakePage("https://portal.test/resumed"))
        factory = _PlaywrightFactory([first_context, second_context])
        provider = LocalPlaywrightSessionProvider(starter=factory)
        session = await provider.prepare(_request(tmp_path))

        assert await provider.current_url(session) == "https://portal.test/start"
        assert factory.chromium.launches[0] == {
            "user_data_dir": str(tmp_path / "profile"),
            "headless": False,
            "viewport": {"width": 1440, "height": 900},
            "accept_downloads": True,
            "locale": "en-IN",
            "timezone_id": "Asia/Kolkata",
        }

        await provider.hibernate(session, _gate())
        assert first_context.closed is True
        assert provider.page_handle(session) is None

        await provider.resume(session, _gate())
        assert await provider.current_url(session) == "https://portal.test/resumed"

        with pytest.raises(RuntimeError, match="close the browser context"):
            await provider.snapshot_profile(session)

        await provider.close(session)
        assert second_context.closed is True
        await provider.snapshot_profile(session)

    asyncio.run(scenario())


def test_session_manager_coordinates_live_view_and_takeover(tmp_path: Path) -> None:
    async def scenario() -> None:
        factory = _PlaywrightFactory([_FakeContext(_FakePage("https://portal.test"))])
        live_view = _RecordingLiveView()
        manager = BrowserSessionManager(
            provider=LocalPlaywrightSessionProvider(starter=factory),
            live_view=live_view,
        )

        await manager.check()
        await manager.prepare(_request(tmp_path))
        assert manager.live_view("run_1") == LiveViewSession(
            provider="fake",
            display=":1",
            url="https://view.test",
        )

        await manager.grant_takeover(_grant())
        assert manager.live_view("run_1") is not None
        assert manager.live_view("run_1").interactive is True  # type: ignore[union-attr]
        assert live_view.grants == [_grant()]

        await manager.close("run_1")
        assert live_view.stops == 1

    asyncio.run(scenario())


def test_kasmvnc_disabled_and_configuration_validation() -> None:
    async def scenario() -> None:
        disabled = KasmVncLiveViewAdapter(KasmVncConfig())
        assert await disabled.start(run_id="run_1") is None
        await disabled.stop()

        missing_password = KasmVncLiveViewAdapter(KasmVncConfig(enabled=True))
        with pytest.raises(RuntimeError, match="requires a password"):
            await missing_password.check()

        configured = KasmVncConfig(enabled=True, password=SecretStr("secret"))
        assert configured.password is not None
        assert str(configured.password) == "**********"

    asyncio.run(scenario())
