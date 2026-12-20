"""Continuous navigation firewall for the Stagehand tier (P1 #3 remaining).

Covers the decision logic (pure), the CDP wiring (fake Playwright), the adapter
integration (real firewall + fake starter), and — when the real local Stagehand
binary + Playwright are installed — the end-to-end proof that a navigation the
STAGEHAND binary itself triggers is blocked (the whole point: a start-URL check
is not enough).
"""

from __future__ import annotations

import asyncio
import importlib.util
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from pydantic import SecretStr
from repkate_agent_browser.contracts import (
    AgentBrowserGoal,
    BrowserExecutionMode,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
)
from repkate_agent_browser.execution.adapters.firewall import (
    CdpNavigationFirewall,
    FirewallReport,
    navigation_blocked,
)

# ── decision logic (pure) ────────────────────────────────────────────────────────


def test_navigation_blocked_only_documents_off_the_allowlist() -> None:
    allowed = {"https://ok.test"}
    common = {"is_navigation": True, "resource_type": "document"}
    assert navigation_blocked(url="https://evil.test/x", allowed=allowed, **common) is True
    assert navigation_blocked(url="https://ok.test/deep", allowed=allowed, **common) is False
    # scheme/port are part of the origin (dbf5774): an http downgrade is blocked
    assert navigation_blocked(url="http://ok.test/x", allowed=allowed, **common) is True
    # a subresource / XHR to a disallowed origin is page content, not the agent
    # steering itself away — not policed here
    assert (
        navigation_blocked(
            url="https://evil.test/a.png",
            is_navigation=False,
            resource_type="image",
            allowed=allowed,
        )
        is False
    )
    assert (
        navigation_blocked(
            url="https://evil.test/api", is_navigation=True, resource_type="xhr", allowed=allowed
        )
        is False
    )
    # no usable origin → blocked (fail closed)
    assert navigation_blocked(url="mailto:x@y.z", allowed=allowed, **common) is True


def test_navigation_allow_all_blocks_nothing() -> None:
    # An explicit allow-all (["*"]) policy normalizes to an EMPTY origin set, so
    # without the allow_all short-circuit every navigation would be aborted — the
    # opposite of the wildcard's intent. Nothing (not even a no-origin URL) is
    # blocked when allow_all is set.
    common = {"is_navigation": True, "resource_type": "document"}
    assert (
        navigation_blocked(url="https://anything.test/x", allowed=set(), allow_all=True, **common)
        is False
    )
    assert navigation_blocked(url="mailto:x@y.z", allowed=set(), allow_all=True, **common) is False


# ── CDP wiring (fake Playwright) ─────────────────────────────────────────────────


class _FakeRoute:
    def __init__(self) -> None:
        self.aborted: str | None = None
        self.continued = False

    async def abort(self, reason: str) -> None:
        self.aborted = reason

    async def continue_(self) -> None:
        self.continued = True


class _FakeRequest:
    def __init__(self, url: str, *, nav: bool = True, resource_type: str = "document") -> None:
        self.url = url
        self._nav = nav
        self.resource_type = resource_type

    def is_navigation_request(self) -> bool:
        return self._nav


class _FakeContext:
    def __init__(self) -> None:
        self.guard: Any = None

    async def route(self, pattern: str, handler: Any) -> None:
        self.guard = handler


class _FakeBrowser:
    def __init__(self, ctx: _FakeContext) -> None:
        self.contexts = [ctx]
        self.disconnected = False

    def disconnect(self) -> None:
        self.disconnected = True


class _FakeChromium:
    def __init__(self, browser: _FakeBrowser) -> None:
        self._browser = browser
        self.cdp_url: str | None = None

    async def connect_over_cdp(self, cdp_url: str) -> _FakeBrowser:
        self.cdp_url = cdp_url
        return self._browser


class _FakePlaywright:
    def __init__(self, browser: _FakeBrowser) -> None:
        self.chromium = _FakeChromium(browser)
        self.stopped = False

    async def stop(self) -> None:
        self.stopped = True


def test_firewall_installs_route_and_aborts_only_disallowed_documents() -> None:
    async def scenario() -> None:
        ctx = _FakeContext()
        browser = _FakeBrowser(ctx)
        pw = _FakePlaywright(browser)

        async def starter() -> _FakePlaywright:
            return pw

        firewall = CdpNavigationFirewall(starter=starter)
        async with firewall.guarding("ws://cdp/x", ("https://ok.test",)) as report:
            assert isinstance(report, FirewallReport)
            assert pw.chromium.cdp_url == "ws://cdp/x"
            assert ctx.guard is not None

            allowed = _FakeRoute()
            await ctx.guard(allowed, _FakeRequest("https://ok.test/page"))
            assert allowed.continued and allowed.aborted is None

            denied = _FakeRoute()
            await ctx.guard(denied, _FakeRequest("https://evil.test/page"))
            assert denied.aborted == "blockedbyclient"
            assert report.blocked_urls == ["https://evil.test/page"]

        # our connection is DETACHED, not closed (closing kills the shared browser)
        assert browser.disconnected is True
        assert pw.stopped is True

    asyncio.run(scenario())


# ── adapter integration (real firewall + fake starter + fake stagehand) ──────────


class _FakeStagehandSessions:
    async def navigate(self, **kwargs: Any) -> None:
        return None

    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        return {"data": {"result": {"success": True, "outputs": {"ok": True}}}}


class _FakeStagehandClient:
    def __init__(self) -> None:
        self.sessions = _FakeStagehandSessions()


def test_stagehand_execute_runs_inside_the_firewall_bound_to_the_session_cdp() -> None:
    from repkate_agent_browser.adapters.stagehand import StagehandExecutionAdapter

    async def scenario() -> None:
        ctx = _FakeContext()
        browser = _FakeBrowser(ctx)
        pw = _FakePlaywright(browser)

        async def starter() -> _FakePlaywright:
            return pw

        firewall = CdpNavigationFirewall(starter=starter)

        class _Resolver:
            def resolve(self, session: BrowserSessionHandle) -> tuple[Any, str]:
                return _FakeStagehandClient(), "sh_1"

        adapter = StagehandExecutionAdapter(
            resolver=_Resolver(), model_name="openai/x", firewall=firewall
        )
        session = BrowserSessionHandle(
            run_id="r",
            provider="stagehand-local",
            provider_session_id="s",
            cdp_url=SecretStr("ws://127.0.0.1:9/secret"),
            supported_strategies=(BrowserStrategy.PLAYWRIGHT, BrowserStrategy.STAGEHAND),
        )
        result = await adapter.execute(
            session,
            AgentBrowserGoal(instruction="do it"),
            BrowserFallbackPolicy(
                mode=BrowserExecutionMode.STAGEHAND_ONLY,
                allowed_origins=("https://services.gst.gov.in",),
            ),
        )
        assert result.status == "completed"
        # the firewall attached to THIS session's cdp url before the agent ran
        assert pw.chromium.cdp_url == "ws://127.0.0.1:9/secret"
        assert ctx.guard is not None
        assert browser.disconnected is True  # detached after the op

    asyncio.run(scenario())


def test_firewall_attach_failure_fails_closed() -> None:
    """If the firewall can't attach, the agent must NOT run unprotected — the
    exception propagates out of execute (not swallowed into a 'failed' result)."""

    async def scenario() -> None:
        from repkate_agent_browser.adapters.stagehand import StagehandExecutionAdapter

        async def broken_starter() -> Any:
            raise RuntimeError("no playwright in this image")

        firewall = CdpNavigationFirewall(starter=broken_starter)

        class _Resolver:
            def resolve(self, session: BrowserSessionHandle) -> tuple[Any, str]:
                raise AssertionError("agent must not run when the firewall can't attach")

        adapter = StagehandExecutionAdapter(
            resolver=_Resolver(), model_name="openai/x", firewall=firewall
        )
        session = BrowserSessionHandle(
            run_id="r",
            provider="stagehand-local",
            provider_session_id="s",
            cdp_url=SecretStr("ws://127.0.0.1:9/secret"),
            supported_strategies=(BrowserStrategy.STAGEHAND,),
        )
        with pytest.raises(RuntimeError, match="no playwright"):
            await adapter.execute(
                session,
                AgentBrowserGoal(instruction="do it"),
                BrowserFallbackPolicy(
                    mode=BrowserExecutionMode.STAGEHAND_ONLY,
                    allowed_origins=("https://x.test",),
                ),
            )

    asyncio.run(scenario())


# ── real-browser proof (skipped without the local Stagehand binary + Playwright) ──


def _stagehand_stack_available() -> bool:
    return (
        importlib.util.find_spec("stagehand") is not None
        and importlib.util.find_spec("playwright") is not None
    )


class _OkHandler(BaseHTTPRequestHandler):
    def log_message(self, *a: Any) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        body = b"<html><body><h1>ok</h1></body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _serve_local() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _OkHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


@pytest.mark.skipif(
    not _stagehand_stack_available(), reason="local Stagehand binary + Playwright not installed"
)
def test_real_browser_firewall_blocks_a_stagehand_triggered_navigation() -> None:
    """The proof the fakes can't give: a navigation the Stagehand BINARY itself
    triggers (via its own CDP connection) is aborted by our firewall installed on
    a separate connection. Local-only origins (two ports) — no external network."""
    import stagehand

    async def scenario() -> None:
        allowed = f"http://127.0.0.1:{_serve_local()}"
        disallowed = f"http://127.0.0.1:{_serve_local()}"
        client = stagehand.AsyncStagehand(
            server="local", model_api_key="sk-fake", local_headless=True
        )
        started = await client.sessions.start(
            model_name="openai/gpt-4o-mini",
            browser={"type": "local", "launchOptions": {"headless": True}},
        )
        cdp_url = started.data.cdp_url
        sid = started.data.session_id
        try:
            firewall = CdpNavigationFirewall()
            async with firewall.guarding(cdp_url, (allowed,)) as report:
                # allowed origin loads; the Stagehand binary triggers the nav
                await client.sessions.navigate(id=sid, url=allowed + "/")
                await asyncio.sleep(0.3)
                # disallowed origin — Stagehand triggers it, firewall must abort
                await client.sessions.navigate(id=sid, url=disallowed + "/")
                await asyncio.sleep(0.5)
                assert any(disallowed in url for url in report.blocked_urls), report.blocked_urls
        finally:
            await client.close()

    asyncio.run(scenario())
