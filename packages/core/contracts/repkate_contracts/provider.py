"""Provider manifests: one discoverable declaration per capability provider."""

from __future__ import annotations

from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .connection import ConnectionSpec

ProviderCategory = Literal[
    "connector",
    "mcp",
    "browser",
    "ai_agent",
    "agent",
    "human",
    "artifact",
    "transform",
    "logic",
]
ProviderRunner = Literal["mcp", "native", "browser", "human"]
ProviderProtocol = Literal["request_response", "webhook", "poll", "subscription", "internal"]


def _default_protocols() -> set[ProviderProtocol]:
    return {"request_response"}


class ProviderManifest(BaseModel):
    """Static provider metadata consumed by build-time discovery.

    ``capability_modules`` are module names relative to the manifest package.
    They are imported only after this manifest validates, avoiding the previous
    recursive import of every module in the capabilities package.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    display_name: str = Field(min_length=1)
    category: ProviderCategory
    runner: ProviderRunner
    connection: ConnectionSpec | Literal["none", "platform"]
    protocols: set[ProviderProtocol] = Field(default_factory=_default_protocols)
    capability_modules: tuple[str, ...] = ("functions",)
    icon_url: str | None = Field(default=None, min_length=1, max_length=1000)
    base_url: str | None = None
    allowed_hosts: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _http_policy_is_complete(self) -> Self:
        if self.icon_url is not None:
            icon = urlsplit(self.icon_url)
            if icon.scheme != "https" or not icon.hostname:
                raise ValueError("provider icon_url must be an absolute HTTPS URL")
            if icon.username or icon.password:
                raise ValueError("provider icon_url must not contain credentials")
        if self.base_url is None:
            if self.allowed_hosts:
                raise ValueError("allowed_hosts requires base_url")
            if isinstance(self.connection, ConnectionSpec) and self.connection.origin is not None:
                return self
            return self
        parsed = urlsplit(self.base_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("provider base_url must be an absolute HTTPS URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("provider base_url must not contain credentials/query/fragment")
        normalized = {host.lower().rstrip(".") for host in self.allowed_hosts}
        if parsed.hostname.lower().rstrip(".") not in normalized:
            raise ValueError("provider base_url host must appear in allowed_hosts")
        return self
