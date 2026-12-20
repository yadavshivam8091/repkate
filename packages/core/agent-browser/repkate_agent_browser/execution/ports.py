"""Provider-independent browser session and live-view ports."""

from typing import Any, Protocol

from repkate_agent_browser.contracts import (
    BrowserGateRequest,
    BrowserRunSession,
    BrowserSessionHandle,
    BrowserSessionRequest,
    BrowserTakeoverGrant,
    LiveViewSession,
)


class BrowserSessionProviderPort(Protocol):
    """Own a browser process/context while hiding provider-specific handles."""

    async def check(self) -> None: ...

    async def prepare(self, request: BrowserSessionRequest) -> BrowserRunSession: ...

    def page_handle(self, session: BrowserRunSession) -> Any | None: ...

    def session_handle(self, session: BrowserRunSession) -> BrowserSessionHandle: ...

    async def current_url(self, session: BrowserRunSession) -> str | None: ...

    async def hibernate(
        self,
        session: BrowserRunSession,
        request: BrowserGateRequest,
    ) -> None: ...

    async def resume(
        self,
        session: BrowserRunSession,
        request: BrowserGateRequest,
    ) -> None: ...

    async def grant_takeover(
        self,
        session: BrowserRunSession,
        grant: BrowserTakeoverGrant,
    ) -> None: ...

    async def snapshot_profile(self, session: BrowserRunSession) -> None: ...

    async def close(self, session: BrowserRunSession) -> None: ...

    async def aclose(self) -> None: ...


class LiveViewPort(Protocol):
    """Expose the headed browser display without coupling the engine to KasmVNC."""

    async def check(self) -> None: ...

    async def start(self, *, run_id: str) -> LiveViewSession | None: ...

    async def grant_takeover(self, grant: BrowserTakeoverGrant) -> LiveViewSession | None: ...

    async def stop(self) -> None: ...


__all__ = ["BrowserSessionProviderPort", "LiveViewPort"]
