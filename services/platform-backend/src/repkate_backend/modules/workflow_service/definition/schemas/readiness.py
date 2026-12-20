"""Readiness API schemas (the `/workflows/{id}/readiness` response)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import (
    CapabilityStatus,
    ConnectHint,
)
from repkate_backend.modules.workflow_service.orchestration.readiness_types import (
    ConnectionRequirement,
    ReadinessResult,
    Requirement,
)
from repkate_backend.shared.interactions import ClarificationItem


class RequirementOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    key: str
    label: str
    provider_ref: str | None = None
    required: bool = True
    resolve_at: str = "provision"
    capability: str | None = None
    portal: str | None = None
    connector: str | None = None

    @classmethod
    def from_requirement(cls, req: Requirement) -> RequirementOut:
        return cls(
            type=req.type,
            key=req.key,
            label=req.label,
            provider_ref=req.provider_ref,
            required=req.required,
            resolve_at=req.resolve_at,
            capability=req.capability,
            portal=req.portal,
            connector=req.connector,
        )


class ConnectionRequirementOut(BaseModel):
    """UI-ready connection state; clients render it without policy inference."""

    model_config = ConfigDict(extra="forbid")

    key: str
    provider_ref: str
    requirement_refs: list[str]
    label: str
    required: bool
    resolve_at: str
    required_at: str
    status: CapabilityStatus
    requires_connection: bool
    available: bool
    connected: bool
    needs_connection: bool
    blocks_provisioning: bool
    connect: ConnectHint | None = None

    @classmethod
    def from_requirement(
        cls, req: ConnectionRequirement
    ) -> ConnectionRequirementOut:
        return cls(
            key=req.key,
            provider_ref=req.provider_ref,
            requirement_refs=list(req.requirement_refs),
            label=req.label,
            required=req.required,
            resolve_at=req.resolve_at,
            required_at=req.required_at,
            status=req.status,
            requires_connection=req.requires_connection,
            available=req.available,
            connected=req.connected,
            needs_connection=req.needs_connection,
            blocks_provisioning=req.blocks_provisioning,
            connect=req.connect,
        )


class ReadinessOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ready: bool
    missing: list[RequirementOut]
    satisfied: list[RequirementOut]
    connections: list[ConnectionRequirementOut]
    #: The same blockers as questions a person can answer — connections first,
    #: then declared blanks, then step parameters. Includes what only the
    #: deploy-check knows, so this list and the publish gate cannot disagree.
    outstanding: list[ClarificationItem] = Field(default_factory=list)

    @classmethod
    def from_result(
        cls, result: ReadinessResult, outstanding: list[ClarificationItem] | None = None
    ) -> ReadinessOut:
        items = outstanding or []
        return cls(
            # Ready means PUBLISHABLE. Connections and blanks were always
            # counted; step parameters were not, so this said yes to workflows
            # the deploy gate then refused. Anything a person must still answer
            # makes it a no.
            ready=result.ready and not any(item.required for item in items),
            missing=[RequirementOut.from_requirement(r) for r in result.missing],
            satisfied=[RequirementOut.from_requirement(r) for r in result.satisfied],
            connections=[
                ConnectionRequirementOut.from_requirement(r)
                for r in result.connections
            ],
            outstanding=items,
        )
