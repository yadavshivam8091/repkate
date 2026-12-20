"""Continuous navigation firewall for CDP-driven agent tiers (Stagehand).

The Stagehand binary owns its own browser and exposes no allowed-domains knob, so
a start-URL check leaves every subsequent navigation unpoliced — an agent that
follows a hostile link or is prompt-injected into navigating away is not stopped.

This attaches a SECOND Playwright connection over the same CDP endpoint and
installs request interception that ABORTS any top-level navigation whose origin
is not on the allow-list. Verified against the real local Stagehand binary: the
interception catches navigations the Stagehand binary itself triggers (via its
own separate CDP connection), not only navigations we initiate — so it is a
genuine continuous firewall, not a start-only check.

Fails CLOSED: if the firewall cannot attach, the caller must not run the agent
unprotected — the exception propagates.
"""

from __future__ import annotations

import importlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from typing import Any, Protocol

from repkate_agent_browser.adapters._shared import (
    allowed_origin_set,
    is_allow_all_origins,
    origin_of,
)


def navigation_blocked(
    *,
    url: str,
    is_navigation: bool,
    resource_type: str,
    allowed: set[str],
    allow_all: bool = False,
) -> bool:
    """Should this request be aborted? Only top-level document navigations are
    policed (subresources/XHR are page content, not the agent steering itself to
    a new origin). A URL with no usable origin is blocked (fail closed). An
    explicit allow-all (``["*"]``) policy blocks nothing — without this the
    normalized ``allowed`` set is EMPTY and every navigation would be aborted."""
    if allow_all:
        return False
    if not (is_navigation and resource_type == "document"):
        return False
    origin = origin_of(url)
    return origin is None or origin not in allowed


@dataclass
class FirewallReport:
    """Origins the firewall refused during the guarded scope (for evidence/logs)."""

    blocked_urls: list[str] = field(default_factory=list)


class PlaywrightStarter(Protocol):
    async def __call__(self) -> Any: ...


class CdpNavigationFirewall:
    def __init__(self, *, starter: PlaywrightStarter | None = None) -> None:
        self._starter = starter or _start_playwright

    @asynccontextmanager
    async def guarding(
        self, cdp_url: str, allowed_origins: tuple[str, ...]
    ) -> AsyncIterator[FirewallReport]:
        """Enforce the origin allow-list on every navigation for the scope's life.

        Detaches our own connection on exit (``disconnect``, never ``close`` —
        closing would kill the agent's shared browser)."""
        allow = allowed_origin_set(allowed_origins)
        allow_all = is_allow_all_origins(allowed_origins)
        report = FirewallReport()
        playwright = await self._starter()
        browser: Any | None = None
        try:
            browser = await playwright.chromium.connect_over_cdp(cdp_url)
            contexts = list(getattr(browser, "contexts", ()) or ())
            if not contexts:
                contexts = [await browser.new_context()]

            async def guard(route: Any, request: Any) -> None:
                if navigation_blocked(
                    url=request.url,
                    is_navigation=request.is_navigation_request(),
                    resource_type=request.resource_type,
                    allowed=allow,
                    allow_all=allow_all,
                ):
                    report.blocked_urls.append(request.url)
                    await route.abort("blockedbyclient")
                    return
                await route.continue_()

            for context in contexts:
                await context.route("**/*", guard)
            yield report
        finally:
            if browser is not None:
                await _disconnect(browser)
            with suppress(Exception):
                await playwright.stop()


async def _disconnect(browser: Any) -> None:
    disconnect = getattr(browser, "disconnect", None)
    if disconnect is None:
        return
    with suppress(Exception):
        value = disconnect()
        if hasattr(value, "__await__"):
            await value


async def _start_playwright() -> Any:
    module = importlib.import_module("playwright.async_api")
    return await module.async_playwright().start()


__all__ = ["CdpNavigationFirewall", "FirewallReport", "navigation_blocked"]
