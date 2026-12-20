"""HTTP-safe connection lifecycle contracts; secret values never appear in responses."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ConnectionConfigOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connector: str
    provider: str
    kind: str
    fields: list[dict[str, Any]] = Field(default_factory=list)
    oauth: dict[str, Any] | None = None
    handled_by_runtime_browser_flow: bool = False


class BeginConnectionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    authorize_url: str | None = None
    handled_by_runtime_browser_flow: bool = False


class CompleteConnectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = None
    state: str | None = None
    fields: dict[str, str] = Field(default_factory=dict)


class ConnectionStatusOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connector: str
    status: Literal["connected", "failed", "disconnected", "not_applicable"]
    credential_ref: str | None = None
    validated: bool = False
    reason: str | None = None
    handled_by_runtime_browser_flow: bool = False
    refreshed: bool = False


class WorkflowUsageOut(BaseModel):
    """One workflow that references a connection's credential."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    name: str
    status: str


class ConnectionUsageOut(BaseModel):
    """Impact preview shown before disconnecting: which workflows use this
    connection's credential and would stop working. Nothing is modified — the
    workflows are only listed as a warning."""

    model_config = ConfigDict(extra="forbid")

    connector: str
    in_use: bool
    workflows: list[WorkflowUsageOut] = Field(default_factory=list)


class RuntimeConnectionStatusOut(BaseModel):
    """Non-secret connection metadata exposed to a scoped runtime."""

    model_config = ConfigDict(extra="forbid")

    connector: str
    connection_type: Literal["oauth", "credential", "guided_login", "platform"]
    connected: bool
    credential_ref: str | None = None
