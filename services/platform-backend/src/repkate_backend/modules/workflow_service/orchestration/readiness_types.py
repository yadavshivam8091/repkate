"""Ports + value objects for the shared workflow readiness validator. Readiness is a deterministic check (no LLM): given a workflow's requirements"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import (
    CapabilityStatus,
    ConnectHint,
)
from repkate_backend.modules.workflow_service.definition.schemas import (
    ContinueWorkflowOrchestrationRequest,
    WorkflowDocument,
)


@dataclass(frozen=True, slots=True)
class Requirement:
    type: str
    key: str
    label: str
    provider_ref: str | None = None
    required: bool = True
    resolve_at: str = "provision"
    field_type: str | None = None
    schedule_default: bool = False
    capability: str | None = None
    portal: str | None = None
    connector: str | None = None


@dataclass(frozen=True, slots=True)
class ConnectionRequirement:
    """A workflow connection policy joined with account-specific catalog state."""

    key: str
    provider_ref: str
    requirement_refs: tuple[str, ...]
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


@dataclass(frozen=True, slots=True)
class ReadinessResult:
    ready: bool
    missing: list[Requirement] = field(default_factory=list)
    satisfied: list[Requirement] = field(default_factory=list)
    connections: list[ConnectionRequirement] = field(default_factory=list)


class ReadinessCheckerPort(Protocol):
    async def check(
        self,
        workflow_json: WorkflowDocument,
        account_id: str,
        workflow_id: str | None = None,
        available: ContinueWorkflowOrchestrationRequest | None = None,
    ) -> ReadinessResult: ...
