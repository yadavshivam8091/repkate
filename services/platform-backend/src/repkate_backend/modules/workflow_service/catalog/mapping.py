"""Single map.v1 validator used by composition and deployment; adapter-free.

The boundary where a raw document meets validation, and therefore the ONE place
that asks which kind it is. Everything past this line is the kind's own
implementation (`workflow_service/kinds/`) — no branch here, no second lookup
there.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from repkate_backend.modules.workflow_service.kinds import resolve
from repkate_backend.modules.workflow_service.mapping import (
    MappingError,
    MappingValidationResult,
)

from .entry import CapabilityCatalogEntry


class WorkflowMappingValidator:
    """Validate a workflow document against the catalog it will run against."""

    def validate(
        self, raw: dict[str, Any], catalog_entries: Sequence[CapabilityCatalogEntry]
    ) -> MappingValidationResult:
        """Raw documents only. A caller holding a MODEL dumps it itself — that
        keeps `by_alias` its problem, not a thing this layer guesses at."""
        return resolve(raw).validate(raw, catalog_entries)


def catalog_capability_ref(entry: CapabilityCatalogEntry) -> str:
    """Return the bare validator/deploy identity for one catalog row.

    Every capability ref is ``category.provider.action``. ``entry.version`` stays a
    separate structured field for lifecycle and deploy-image tracking.
    """
    return entry.capability_ref


def format_mapping_errors(errors: list[MappingError]) -> str:
    """Lossless repair text: every shared error field appears without paraphrase."""
    return "\n".join(
        f"op_id={error.op_id} where={error.where} code={error.code} message={error.message}"
        for error in errors
    )


__all__ = [
    "MappingValidationResult",
    "WorkflowMappingValidator",
    "format_mapping_errors",
    "catalog_capability_ref",
]
