"""Attach deterministic Playwright automation to a provider-owned CDP session."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from repkate_agent_browser.contracts import BrowserSessionHandle, BrowserStrategy

from .direct_playwright import DirectPlaywrightAdapter


class PlaywrightStarter(Protocol):
    async def __call__(self) -> Any: ...


@dataclass
class CdpPlaywrightAttachment:
    """One CDP client attachment. Closing it must not close the provider browser."""

    playwright: Any
    browser: Any
    automation: DirectPlaywrightAdapter

    async def aclose(self) -> None:
        disconnect = getattr(self.browser, "disconnect", None)
        if disconnect is not None:
            value = disconnect()
            if hasattr(value, "__await__"):
                await value
        await self.playwright.stop()


class PlaywrightCdpAutomationFactory:
    def __init__(self, *, starter: PlaywrightStarter | None = None) -> None:
        self._starter = starter or _start_playwright

    async def attach(
        self,
        session: BrowserSessionHandle,
        *,
        download_dir: Path,
        max_download_bytes: int,
    ) -> CdpPlaywrightAttachment:
        session.require_strategy(BrowserStrategy.PLAYWRIGHT)
        playwright = await self._starter()
        try:
            browser = await playwright.chromium.connect_over_cdp(session.require_cdp_url())
            contexts = list(getattr(browser, "contexts", ()) or ())
            if not contexts:
                raise RuntimeError("CDP browser exposed no context")
            pages = list(getattr(contexts[0], "pages", ()) or ())
            page = pages[0] if pages else await contexts[0].new_page()
        except BaseException:
            await playwright.stop()
            raise
        return CdpPlaywrightAttachment(
            playwright=playwright,
            browser=browser,
            automation=DirectPlaywrightAdapter(
                page,
                download_dir=download_dir,
                max_download_bytes=max_download_bytes,
            ),
        )


async def _start_playwright() -> Any:
    module = importlib.import_module("playwright.async_api")
    return await module.async_playwright().start()


__all__ = ["CdpPlaywrightAttachment", "PlaywrightCdpAutomationFactory"]
