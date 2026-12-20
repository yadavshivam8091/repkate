"""Browser wire environment plus execution-only launch options."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from repkate_contracts.recipe import BrowserEnvironment, BrowserViewport


class BrowserLaunchOptions(BaseModel):
    """Host-controlled options that are never accepted from a stored recipe."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    executable_path: Path | None = None
    remote_debugging_port: int | None = Field(default=None, ge=1, le=65535)
    #: run-scoped output dir for downloads an AGENT (Stagehand) itself triggers.
    #: Our own Playwright automation captures downloads via its own per-op
    #: Download-event API regardless of this (see DirectPlaywrightAdapter) — this
    #: field only matters to providers that launch a browser we don't otherwise
    #: control per-op (Stagehand's local session).
    downloads_dir: Path | None = None


__all__ = ["BrowserEnvironment", "BrowserLaunchOptions", "BrowserViewport"]
