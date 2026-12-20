"""Local Playwright-backed Chromium session provider."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, Protocol

from repkate_agent_browser.contracts import (
    BrowserEnvironment,
    BrowserGateRequest,
    BrowserLaunchOptions,
    BrowserRunSession,
    BrowserSessionHandle,
    BrowserSessionRequest,
    BrowserStrategy,
    BrowserTakeoverGrant,
)


class PlaywrightStarter(Protocol):
    async def __call__(self) -> Any: ...


@dataclass
class _PlaywrightHandle:
    playwright: Any
    context: Any
    page: Any


class LocalPlaywrightSessionProvider:
    """Launch one persistent local Chromium context per browser-backed run."""

    def __init__(self, *, starter: PlaywrightStarter | None = None) -> None:
        self._starter = starter or _start_playwright
        self._handles: dict[str, _PlaywrightHandle] = {}
        self._requests: dict[str, BrowserSessionRequest] = {}

    async def check(self) -> None:
        """Static validation is performed for each request's pinned environment."""

    async def prepare(self, request: BrowserSessionRequest) -> BrowserRunSession:
        provider_session_id = f"playwright:{request.run_id}"
        if provider_session_id in self._requests:
            raise ValueError(f"Playwright session already exists for run {request.run_id!r}")
        _validate_environment(request)
        request.profile_dir.mkdir(parents=True, exist_ok=True)
        handle = await self._launch(request)
        self._handles[provider_session_id] = handle
        self._requests[provider_session_id] = request
        session_handle = BrowserSessionHandle(
            run_id=request.run_id,
            provider="playwright",
            provider_session_id=provider_session_id,
            profile_ref=request.profile_ref,
            owner=BrowserStrategy.PLAYWRIGHT,
            supported_strategies=(BrowserStrategy.PLAYWRIGHT,),
        )
        return BrowserRunSession(
            run_id=request.run_id,
            profile_ref=request.profile_ref,
            profile_dir=request.profile_dir,
            provider_session_id=provider_session_id,
            handle=session_handle,
            metadata={
                "provider": "playwright",
                "headless": request.environment.headless,
                "viewport": request.environment.viewport.model_dump(),
                "state": "active",
            },
        )

    def page_handle(self, session: BrowserRunSession) -> Any | None:
        handle = self._handles.get(session.provider_session_id)
        return None if handle is None else handle.page

    def session_handle(self, session: BrowserRunSession) -> BrowserSessionHandle:
        if session.handle is None:
            raise RuntimeError("Playwright session has no provider handle")
        return session.handle

    async def current_url(self, session: BrowserRunSession) -> str | None:
        page = self.page_handle(session)
        return str(getattr(page, "url", "")) or None

    async def hibernate(
        self,
        session: BrowserRunSession,
        request: BrowserGateRequest,
    ) -> None:
        if request.run_id != session.run_id:
            raise ValueError("browser gate run_id does not match the active session")
        await self._close_handle(session.provider_session_id)
        session.metadata.update({"state": "hibernated", "gate_id": request.gate_id})

    async def resume(
        self,
        session: BrowserRunSession,
        request: BrowserGateRequest,
    ) -> None:
        if request.run_id != session.run_id:
            raise ValueError("browser gate run_id does not match the active session")
        if session.provider_session_id in self._handles:
            raise ValueError("cannot resume a browser session that is still active")
        stored = self._requests.get(session.provider_session_id)
        if stored is None:
            raise KeyError(f"missing launch request for session {session.provider_session_id!r}")
        self._handles[session.provider_session_id] = await self._launch(stored)
        session.metadata.update({"state": "active", "gate_id": request.gate_id})

    async def grant_takeover(
        self,
        session: BrowserRunSession,
        grant: BrowserTakeoverGrant,
    ) -> None:
        if grant.run_id != session.run_id:
            raise ValueError("takeover grant run_id does not match the active session")
        if session.provider_session_id not in self._handles:
            raise RuntimeError("cannot grant takeover for a hibernated browser session")
        session.metadata.update(
            {
                "takeover_granted": True,
                "takeover_gate_id": grant.gate_id,
                "takeover_ttl_seconds": grant.ttl_seconds,
            }
        )

    async def snapshot_profile(self, session: BrowserRunSession) -> None:
        if session.provider_session_id in self._handles:
            raise RuntimeError("close the browser context before snapshotting its profile")

    async def close(self, session: BrowserRunSession) -> None:
        await self._close_handle(session.provider_session_id)
        self._requests.pop(session.provider_session_id, None)
        session.metadata["state"] = "closed"

    async def aclose(self) -> None:
        provider_session_ids = list(self._handles)
        for provider_session_id in provider_session_ids:
            await self._close_handle(provider_session_id)
        self._requests.clear()

    async def _launch(self, request: BrowserSessionRequest) -> _PlaywrightHandle:
        playwright = await self._starter()
        try:
            context = await playwright.chromium.launch_persistent_context(
                user_data_dir=str(request.profile_dir),
                **_launch_kwargs(request.environment, request.launch_options),
            )
        except BaseException:
            await playwright.stop()
            raise
        pages = list(getattr(context, "pages", []) or [])
        page = pages[0] if pages else await context.new_page()
        return _PlaywrightHandle(playwright=playwright, context=context, page=page)

    async def _close_handle(self, provider_session_id: str) -> None:
        handle = self._handles.pop(provider_session_id, None)
        if handle is None:
            return
        try:
            await handle.context.close()
        finally:
            await handle.playwright.stop()


def _validate_environment(request: BrowserSessionRequest) -> None:
    executable_path = request.launch_options.executable_path
    if executable_path is not None and not executable_path.exists():
        raise RuntimeError(f"browser executable does not exist: {executable_path}")


def _launch_kwargs(
    environment: BrowserEnvironment, launch_options: BrowserLaunchOptions | None = None
) -> dict[str, Any]:
    launch_options = launch_options or BrowserLaunchOptions()
    kwargs: dict[str, Any] = {
        "headless": environment.headless,
        "viewport": environment.viewport.model_dump(),
        "accept_downloads": environment.accept_downloads,
    }
    if launch_options.executable_path is not None:
        kwargs["executable_path"] = str(launch_options.executable_path)
    if environment.locale is not None:
        kwargs["locale"] = environment.locale
    if environment.timezone_id is not None:
        kwargs["timezone_id"] = environment.timezone_id
    if environment.user_agent is not None:
        kwargs["user_agent"] = environment.user_agent
    args = list(environment.chromium_args)
    if launch_options.remote_debugging_port is not None:
        # training/heal only — the run loop leaves remote_debugging_port unset
        args.append(f"--remote-debugging-port={launch_options.remote_debugging_port}")
    if args:
        kwargs["args"] = args
    return kwargs


async def _start_playwright() -> Any:
    module = importlib.import_module("playwright.async_api")
    return await module.async_playwright().start()


__all__ = ["LocalPlaywrightSessionProvider", "PlaywrightStarter"]
