"""Provider-independent browser session lifecycle coordination."""

from typing import Any

from repkate_agent_browser.contracts import (
    BrowserGateRequest,
    BrowserRunSession,
    BrowserSessionHandle,
    BrowserSessionRequest,
    BrowserTakeoverGrant,
    LiveViewSession,
)

from .ports import BrowserSessionProviderPort, LiveViewPort


class BrowserSessionManager:
    """Own active run sessions and coordinate automation with an optional live view."""

    def __init__(
        self,
        *,
        provider: BrowserSessionProviderPort,
        live_view: LiveViewPort | None = None,
    ) -> None:
        self._provider = provider
        self._live_view = live_view
        self._sessions: dict[str, BrowserRunSession] = {}
        self._live_views: dict[str, LiveViewSession] = {}

    async def check(self) -> None:
        await self._provider.check()
        if self._live_view is not None:
            await self._live_view.check()

    async def prepare(self, request: BrowserSessionRequest) -> BrowserRunSession:
        if request.run_id in self._sessions:
            raise ValueError(f"browser session already exists for run {request.run_id!r}")
        if self._live_view is not None:
            view = await self._live_view.start(run_id=request.run_id)
            if view is not None:
                self._live_views[request.run_id] = view
        try:
            session = await self._provider.prepare(request)
        except BaseException:
            if self._live_view is not None and not self._sessions:
                await self._live_view.stop()
            self._live_views.pop(request.run_id, None)
            raise
        self._sessions[request.run_id] = session
        return session

    def page_handle(self, run_id: str) -> Any | None:
        session = self._sessions.get(run_id)
        return None if session is None else self._provider.page_handle(session)

    def session_handle(self, run_id: str) -> BrowserSessionHandle | None:
        session = self._sessions.get(run_id)
        return None if session is None else self._provider.session_handle(session)

    async def current_url(self, run_id: str) -> str | None:
        session = self._sessions.get(run_id)
        return None if session is None else await self._provider.current_url(session)

    def live_view(self, run_id: str) -> LiveViewSession | None:
        return self._live_views.get(run_id)

    async def hibernate(self, request: BrowserGateRequest) -> None:
        session = self._sessions.get(request.run_id)
        if session is not None:
            await self._provider.hibernate(session, request)

    async def resume(self, request: BrowserGateRequest) -> None:
        session = self._sessions.get(request.run_id)
        if session is not None:
            await self._provider.resume(session, request)

    async def grant_takeover(self, grant: BrowserTakeoverGrant) -> None:
        session = self._sessions.get(grant.run_id)
        if session is None:
            raise KeyError(f"no browser session for run {grant.run_id!r}")
        await self._provider.grant_takeover(session, grant)
        if self._live_view is not None:
            view = await self._live_view.grant_takeover(grant)
            if view is not None:
                self._live_views[grant.run_id] = view

    async def snapshot_profile(self, run_id: str) -> None:
        session = self._sessions.get(run_id)
        if session is not None:
            await self._provider.snapshot_profile(session)

    async def close(self, run_id: str) -> None:
        session = self._sessions.pop(run_id, None)
        self._live_views.pop(run_id, None)
        if session is not None:
            await self._provider.close(session)
        if self._live_view is not None and not self._sessions:
            await self._live_view.stop()

    async def aclose(self) -> None:
        self._sessions.clear()
        self._live_views.clear()
        try:
            await self._provider.aclose()
        finally:
            if self._live_view is not None:
                await self._live_view.stop()


__all__ = ["BrowserSessionManager"]
