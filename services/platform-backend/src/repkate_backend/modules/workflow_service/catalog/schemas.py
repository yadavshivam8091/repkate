"""Application contracts for the hand-curated capability catalog."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from repkate_backend.modules.workflow_service.catalog.mapping import catalog_capability_ref

from .entry import CapabilityCatalogEntry


class PlannerCapability(BaseModel):
    """The deliberately narrow catalog view that may be shown to the LLM."""

    model_config = ConfigDict(extra="forbid")

    capability_ref: str
    display_name: str
    description: str
    tags: list[str]
    connection_type: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    safety: dict[str, Any]

    @classmethod
    def from_catalog_entry(cls, entry: CapabilityCatalogEntry) -> PlannerCapability:
        safety = entry.safety or {
            "effect": "write" if entry.side_effecting else "read",
            "risk": "low",
            "requires_approval": False,
            "supports_idempotency": False,
        }
        return cls(
            capability_ref=catalog_capability_ref(entry),
            display_name=_display_name(entry),
            description=entry.description or _fallback_description(entry),
            tags=entry.tags,
            connection_type=entry.connection,
            input_schema=entry.input_schema,
            output_schema=entry.output_schema,
            safety=safety,
        )


class CapabilityShortlist(BaseModel):
    """Ranked safe entries plus an optional honest capability gap."""

    model_config = ConfigDict(extra="forbid")

    entries: list[PlannerCapability]
    catalog_entries: list[CapabilityCatalogEntry] = Field(exclude=True)
    capability_gap: str | None = None
    alternatives: list[str] = Field(default_factory=list)


def _display_name(entry: CapabilityCatalogEntry) -> str:
    value = f"{entry.provider} {entry.action}"
    return value.replace("_", " ").replace("-", " ").title()


def _fallback_description(entry: CapabilityCatalogEntry) -> str:
    """A capability imported without a description still needs SOMETHING the
    planner can read; its own name is the honest minimum."""
    return f"{entry.provider} {entry.action}".replace("_", " ")
