"""Ports for the capabilities service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from ..entry import CapabilityCatalogEntry
    from .schemas import ConnectionAssessment


@runtime_checkable
class CapabilitySchemaProvider(Protocol):
    """The one row behind a capability, with its real input/output JSON Schemas.

    The picker's projection deliberately drops both (~8,300 rows would carry
    every schema); the detail view needs them, so it reads the catalog directly.
    """

    async def get_action(self, capability_ref: str) -> CapabilityCatalogEntry | None: ...


@runtime_checkable
class ReadinessProvider(Protocol):
    """The subset of external-integration readiness the catalog join needs.

    Returns an object exposing the account's opaque refs (no secrets) by kind.
    """

    async def get_readiness(
        self, account_id: str, workflow_id: str | None = None
    ) -> ReadinessRefs: ...


@runtime_checkable
class ReadinessRefs(Protocol):
    integration_refs: list[str]
    credential_refs: list[str]
    profile_refs: list[str]


@runtime_checkable
class CapabilityConnectionPort(Protocol):
    """Authoritative account connection assessment exposed by the catalog."""

    async def assess_connections(
        self,
        account_id: str,
        provider_refs: set[str],
        workflow_id: str | None = None,
        additional_refs: set[str] | None = None,
    ) -> dict[str, ConnectionAssessment]: ...
