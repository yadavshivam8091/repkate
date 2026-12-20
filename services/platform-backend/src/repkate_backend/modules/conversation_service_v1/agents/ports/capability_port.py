"""CapabilityPort — two-level catalog discovery plus one detail lookup. The ref grammar is a tree (`{category}.{provider}.{action}`), and discovery"""


from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class CapabilityPort(Protocol):
    """Queries the capability catalog."""

    async def search_providers(self, query: str) -> list[dict[str, Any]]:
        """Ranked provider summaries matching the query; [] when nothing does."""
        ...

    async def list_actions(self, provider: str) -> list[dict[str, Any]]:
        """Every action of one provider — compact rows (ref, type, name,
        description, required inputs). Small by construction, never ranked."""
        ...

    async def capability_details(self, capability_ref: str) -> dict[str, Any]:
        """One capability's full input/output schemas, or {available: False}."""
        ...
