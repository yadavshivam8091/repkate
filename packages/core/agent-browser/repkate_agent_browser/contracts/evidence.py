"""Durable evidence and artifact-reference contracts (rev 4 §5.2).

Journal records and side-effect verification carry REFERENCES to durable
evidence, never the raw extracted values (a submission ack, a stored artifact).
The raw value lives in the backend evidence store / object storage; the runtime
holds only the pointer + a digest.
"""

from pydantic import BaseModel, ConfigDict, Field


class EvidenceRef(BaseModel):
    """Pointer to a durable evidence record (e.g. an extracted submission ref)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1)
    kind: str = Field(min_length=1)  # what it proves, e.g. "submission_ack"
    sha256: str = Field(min_length=64, max_length=64)


class ArtifactRef(BaseModel):
    """Pointer to a durable artifact (download) — mirrors repkate_contracts.Artifact."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    artifact_ref: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size: int = Field(ge=0)
    media_type: str = Field(min_length=1)
    filename: str = Field(min_length=1)


__all__ = ["ArtifactRef", "EvidenceRef"]
