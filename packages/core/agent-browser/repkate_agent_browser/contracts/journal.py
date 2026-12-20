"""Portable recipe step-journal record contracts (rev 4 §5).

One append-only JSONL record per step transition. ``checksum`` is sha256 over
the canonical record WITHOUT the checksum field; the reader recomputes and
verifies. Records carry evidence/artifact REFERENCES, never raw values.
"""

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

JournalStatus = Literal["started", "completed", "verified", "unknown", "skipped"]


class JournalRecord(BaseModel):
    """One journal line. ``sequence`` is monotonic within an op's journal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: str = Field(min_length=1)
    op_id: str = Field(min_length=1)
    recipe_digest: str = Field(min_length=64, max_length=64)
    step_id: str = Field(min_length=1)
    attempt: int = Field(ge=1)
    sequence: int = Field(ge=0)
    status: JournalStatus
    ts: str = Field(min_length=1)
    evidence_record_ref: str | None = None
    artifact_ref: str | None = None
    result_ref: str | None = None
    checksum: str = ""

    def _payload(self) -> dict[str, object]:
        payload = self.model_dump(mode="json", exclude={"checksum"})
        # Preserve checksum compatibility with journals written before result snapshots.
        if self.result_ref is None:
            payload.pop("result_ref", None)
        return payload

    def compute_checksum(self) -> str:
        canonical = json.dumps(self._payload(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def sealed(self) -> "JournalRecord":
        """Return a copy with the checksum filled in (write path)."""
        return self.model_copy(update={"checksum": self.compute_checksum()})

    def verify(self) -> bool:
        return bool(self.checksum) and self.checksum == self.compute_checksum()


__all__ = ["JournalRecord", "JournalStatus"]
