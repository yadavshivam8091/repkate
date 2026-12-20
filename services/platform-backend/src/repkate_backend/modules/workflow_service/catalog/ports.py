"""Module-owned persistence port."""

from __future__ import annotations

from typing import Any, Protocol

from .entry import CapabilityCatalogEntry
from .execution import CapabilityExecutionDefinition


class CapabilityCatalogRepositoryPort(Protocol):
    async def list_actions(
        self, *, enabled_only: bool = True, refs: set[str] | None = None
    ) -> list[CapabilityCatalogEntry]:
        """All catalog entries, or only `refs`. Callers that know which
        capabilities they care about must pass them: the full table is ~7,700 rows
        with two JSON schemas each."""
        ...

    async def list_providers(self, *, enabled_only: bool = True) -> list[dict[str, Any]]: ...

    async def get_action(self, capability_ref: str) -> CapabilityCatalogEntry | None: ...

    async def get_execution_definition(
        self, capability_ref: str, version: str
    ) -> dict[str, Any] | None: ...

    async def upsert_execution_definition(
        self, definition: CapabilityExecutionDefinition
    ) -> dict[str, Any]: ...

    async def get_provider_connection(
        self, connector: str
    ) -> tuple[str, dict[str, Any] | None] | None: ...
