"""Capability catalog models — the DATA that crosses runtime → backend (D7/D10/D11).

Capability IMPLEMENTATIONS never cross; these models describe the
``capabilities.json`` projection the runtime scanner exports and the backend
catalog ingests. Forward fields (version/lifecycle/safety/description/tags)
are optional so today's runtime payloads validate and tomorrow's enrich.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .provider import ProviderManifest
from .versions import MAP_VERSION, SYNC_SCHEMA

Lifecycle = Literal["supported", "deprecated"]


class CapabilityIntent(BaseModel):
    """Planner-facing semantics for one capability action.

    ``summary`` states what the action does. ``use_for`` and ``not_for`` make
    selection boundaries explicit so accepting the same JSON type is never
    mistaken for being able to perform the same business operation.
    """

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=500)
    use_for: list[str] = Field(min_length=1, max_length=20)
    not_for: list[str] = Field(default_factory=list, max_length=20)


class Safety(BaseModel):
    """Planner-visible safety policy (D10 rev 2) — never runner/creds/code."""

    model_config = ConfigDict(extra="forbid")

    effect: Literal["read", "write"] = "read"
    risk: Literal["low", "medium", "high"] = "low"
    requires_approval: bool = False
    supports_idempotency: bool = False


class CatalogEntry(BaseModel):
    """One capability declaration as exported by the runtime scanner."""

    model_config = ConfigDict(extra="allow")

    capability: str = Field(min_length=3)
    capability_ref: str = Field(min_length=5)
    category: str
    provider: str
    connector: str
    action: str
    runner: str
    executor: str
    executor_version: str
    connection: str
    side_effecting: bool = False
    has_verifier: bool = False
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    # forward fields (Phase 8b scanner enrichment) — optional today
    version: str = Field(default="1", pattern=r"^[1-9][0-9]*$")
    lifecycle: Lifecycle = "supported"
    is_default: bool = True
    safety: Safety | None = None
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    intent: CapabilityIntent
    #: full connect-time contract (ConnectionSpec dump) — None for bare-string connectors
    connection_spec: dict[str, Any] | None = None
    #: provider-level metadata exported once and repeated on each provider action
    provider_manifest: ProviderManifest | None = None


class SyncEnvelope(BaseModel):
    """The full ``capabilities.sync.v1`` payload (baked artifact == sync body)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_: str = Field(alias="schema")
    map_version: str
    runtime_version: str
    image_ref: str
    count: int = Field(ge=0)
    digest: str = Field(min_length=64, max_length=64)
    entries: list[dict[str, Any]]

    @model_validator(mode="after")
    def _consistent(self) -> SyncEnvelope:
        if self.schema_ != SYNC_SCHEMA:
            raise ValueError(f"schema must be {SYNC_SCHEMA!r}, got {self.schema_!r}")
        if self.count != len(self.entries):
            raise ValueError(f"count {self.count} != {len(self.entries)} entries")
        actual = compute_digest(self.entries)
        if actual != self.digest:
            raise ValueError(
                f"digest mismatch: payload says {self.digest!r}, entries hash to {actual!r}"
            )
        return self

    def map_version_supported(self) -> bool:
        """The sync tripwire: reject ingest when grammar versions diverge."""
        return self.map_version == MAP_VERSION

    def catalog_entries(self) -> list[CatalogEntry]:
        return [CatalogEntry.model_validate(entry) for entry in self.entries]


def compute_digest(entries: list[dict[str, Any]]) -> str:
    """sha256 over canonical JSON — MUST match the runtime's sync.catalog_digest."""
    canonical = json.dumps(entries, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
