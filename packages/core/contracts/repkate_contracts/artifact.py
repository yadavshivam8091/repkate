"""The ONE durable Artifact descriptor (D3) — object everywhere: schema, state, wire.

No local ``path`` field: paths are ephemeral, produced only by the runtime's
``ctx.materialize(artifact)`` at the executor. Durable truth = this descriptor
in run state + the bytes in object storage.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

#: Marker on a JSON-Schema field declaring transport kind artifact (vs scalar/object).
ARTIFACT_KIND = "artifact"


class Artifact(BaseModel):
    """Durable descriptor for file-kind values passed between steps."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    artifact_ref: str = Field(alias="artifactRef", min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size: int = Field(ge=0)
    media_type: str = Field(alias="mediaType", min_length=1)
    filename: str = Field(min_length=1)


def is_artifact_schema(schema: dict[str, Any]) -> bool:
    """True when a JSON-Schema node declares itself artifact-kind.

    The scanner stamps ``kind: artifact`` (``x-kind`` tolerated) on fields whose
    model type is Artifact. The validator uses this to enforce whole-artifact
    passing: refs may hand an artifact on, never path INTO one.
    """
    return schema.get("kind") == ARTIFACT_KIND or schema.get("x-kind") == ARTIFACT_KIND
