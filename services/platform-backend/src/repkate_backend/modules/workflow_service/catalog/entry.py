"""One capability entry, joined from a provider + its action row.

The internal shape the validator/shortlist/deploy-check/picker code reads —
decoupled from the former runtime-image-sync CatalogEntry (the
wire contract), which this catalog no longer speaks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class CapabilityCatalogEntry:
    capability_ref: str
    version: str
    provider: str
    action: str
    #: "action" (invoked by a step) or "trigger" (starts a run).
    type: str
    category: str
    connection: str
    # First/primary auth alternative — enough for the single-spec consumers
    # (generic connection engine, picker). Multi-alternative auth selection
    # is a later enhancement.
    connection_spec: dict[str, Any] | None
    display_name: str
    icon_url: str | None
    description: str
    tags: list[str] = field(default_factory=list)
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    safety: dict[str, Any] | None = None
    executor: dict[str, Any] = field(default_factory=dict)
    is_default: bool = True
    #: UI view class ("email", "message", "table", "agent", …); None = generic form.
    capability_class: str | None = None
    #: `{role, location?, params?, fixed?, rows?, key?, fields?}` — see store/adapter.py.
    store: dict[str, Any] | None = None

    @property
    def side_effecting(self) -> bool:
        return bool(self.safety and self.safety.get("effect") == "write")
