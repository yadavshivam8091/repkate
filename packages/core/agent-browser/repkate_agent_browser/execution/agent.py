"""Ports for LLM-backed browser strategies and strategy transition persistence."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from repkate_agent_browser.contracts import (
    AgentBrowserGoal,
    AgentBrowserResult,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategyTransition,
)


class AgentBrowserPort(Protocol):
    async def execute(
        self,
        session: BrowserSessionHandle,
        goal: AgentBrowserGoal,
        policy: BrowserFallbackPolicy,
        download_dir: Path | None = None,
        *,
        # Stable identity for adapters that cache across runs (e.g. the
        # Stagehand bridge's cache_dir) — NOT run_id, which is unique per run
        # and would make caching permanently inert. Optional/defaulted so
        # adapters that don't cache (SEA, browser-use) can ignore them.
        workflow_version_id: str = "",
        step_id: str = "",
    ) -> AgentBrowserResult: ...


class BrowserTransitionPort(Protocol):
    async def append(self, transition: BrowserStrategyTransition) -> None: ...


__all__ = ["AgentBrowserPort", "BrowserTransitionPort"]
