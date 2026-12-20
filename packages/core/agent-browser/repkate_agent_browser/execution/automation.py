"""BrowserAutomationPort — the deterministic action surface (rev 4 §3).

The port takes ALREADY-SUBSTITUTED concrete values (the firewall resolves refs
before anything reaches here), so an adapter is value-agnostic: it never sees a
secretRef, only the resolved string. Extraction is deterministic; downloads are
expect_download-wrapped; screenshots obey the engine's allowed/masked policy.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from repkate_agent_browser.contracts import Condition, ExtractOp, RecipeStep, SelectorObject


@dataclass(frozen=True)
class StepOutcome:
    """Result of executing one step's action."""

    ok: bool
    matched_rung: int | None  # index into the selector ladder that resolved
    detail: str = ""


@dataclass(frozen=True)
class ExtractResult:
    """A deterministic extraction result bound to its ``into`` name."""

    into: str
    value: Any


@dataclass(frozen=True)
class DownloadedFile:
    """A completed, validated download staged on the workspace."""

    path: Path
    filename: str
    size: int
    sha256: str
    media_type: str


class BrowserResourceLimitExceeded(RuntimeError):
    """A browser-specific resource ceiling was exceeded."""


class BrowserAutomationPort(Protocol):
    """One page's action surface; implemented by DirectPlaywrightAdapter (V1)."""

    async def current_url(self) -> str | None: ...

    async def tab_count(self) -> int: ...

    async def begin_secret_scope(self, allowed_origins: tuple[str, ...]) -> None: ...

    async def end_secret_scope(self) -> None: ...

    async def execute(self, step: RecipeStep, args: list[Any]) -> StepOutcome: ...

    async def assert_condition(self, cond: Condition) -> bool: ...

    async def extract(self, op: ExtractOp) -> ExtractResult: ...

    async def download(self, step: RecipeStep, args: list[Any]) -> DownloadedFile: ...

    async def screenshot(
        self, *, masks: list[SelectorObject], allowed: bool
    ) -> bytes | None: ...


__all__ = [
    "BrowserAutomationPort",
    "BrowserResourceLimitExceeded",
    "DownloadedFile",
    "ExtractResult",
    "StepOutcome",
]
