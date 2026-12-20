"""Browser session and live-view contracts."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .environment import BrowserEnvironment, BrowserLaunchOptions
from .execution import BrowserSessionHandle


class BrowserSessionRequest(BaseModel):
    """Provider-neutral request to create one browser-backed run session."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: str
    profile_ref: str | None = None
    profile_dir: Path
    environment: BrowserEnvironment
    launch_options: BrowserLaunchOptions = Field(default_factory=BrowserLaunchOptions)


@dataclass
class BrowserRunSession:
    """Mutable runtime descriptor; provider handles remain private to the adapter."""

    run_id: str
    profile_ref: str | None
    profile_dir: Path
    provider_session_id: str
    handle: BrowserSessionHandle | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class LiveViewSession(BaseModel):
    """Safe descriptor returned to a host for browser viewing or takeover."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    display: str
    url: str | None = None
    interactive: bool = False


__all__ = ["BrowserRunSession", "BrowserSessionRequest", "LiveViewSession"]
