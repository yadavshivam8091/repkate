"""Browser profile lease, snapshot, and save wire contracts (rev 4 §7).

The lease is FENCED: every save carries the fencing token, and a stale token is
rejected by the store. Saves are compare-and-swap on ``expected_version`` so a
concurrent writer can never silently clobber a newer snapshot.
"""

from pydantic import BaseModel, ConfigDict, Field


class ProfileLease(BaseModel):
    """A cross-container exclusive lease on one browser profile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_ref: str = Field(min_length=1)
    lease_id: str = Field(min_length=1)
    fencing_token: int = Field(ge=0)
    ttl_seconds: int = Field(ge=1)
    version: int = Field(ge=0)  # profile version at acquire time (CAS baseline)


class ProfileSnapshotMeta(BaseModel):
    """Metadata for one encrypted profile archive (bytes live in the store)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_ref: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size: int = Field(ge=0)
    encrypted: bool = True
    file_count: int = Field(ge=0)


class ProfileSaveResult(BaseModel):
    """Outcome of a CAS save."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    saved: bool
    new_version: int | None = None
    conflict_version: int | None = None  # store's version when CAS failed


__all__ = ["ProfileLease", "ProfileSaveResult", "ProfileSnapshotMeta"]
