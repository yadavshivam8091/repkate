"""Connect request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import AliasChoices, BaseModel, Field

from repkate_backend.modules.integration_service.vault import (
    CredentialType,
)

from .guided_login_models import (
    SessionStatus,
)


class ConnectSessionCreate(BaseModel):
    """Request body to start a guided login session."""

    portal_name: str = Field(..., min_length=1, max_length=200)
    credential_name: str = Field(..., min_length=1, max_length=200)
    credential_type: CredentialType = CredentialType.portal


class ConnectSessionComplete(BaseModel):
    """Payload sent by the runtime when login is captured."""

    secret: str = Field(..., min_length=1)


class ConnectSessionOut(BaseModel):
    model_config = {"from_attributes": True}

    id: str
    account_id: str
    portal_name: str
    credential_name: str
    session_token: str
    status: SessionStatus
    credential_id: str | None
    profile_ref: str | None = None
    expires_at: datetime
    error_message: str | None
    takeover_started_at: datetime | None = None
    takeover_closed_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class GuidedLoginSetupCommandOut(BaseModel):
    """Runtime-facing setup command for a guided-login session.

    This intentionally contains lifecycle metadata only. It must never include
    raw profile data, cookies, passwords, OTPs, or encryption keys.
    """

    command_id: str
    account_id: str
    session_id: str
    portal_name: str
    profile_ref: str | None = None
    workspace_path: str
    profile_dir: str
    manual_takeover: dict[str, object] = Field(default_factory=dict)
    expires_at: datetime


class GuidedLoginProfileCompleteIn(BaseModel):
    """Encrypted browser profile upload from the account runtime."""

    encrypted_bundle_b64: str = Field(..., min_length=1)
    key_version: str = Field(..., min_length=1, max_length=120)
    checksum_sha256: str = Field(..., min_length=64, max_length=64)


class GuidedLoginTakeoverOut(BaseModel):
    """Runtime-facing acknowledgement for manual takeover state changes."""

    session_id: str
    status: SessionStatus
    takeover_started_at: datetime | None = None
    takeover_closed_at: datetime | None = None
    expires_at: datetime | None = None


class BrowserProfileSavedOut(BaseModel):
    """Opaque profile reference returned after encrypted profile persistence."""

    profile_ref: str
    session_id: str
    status: SessionStatus
    checksum_sha256: str
    size_bytes: int
    key_version: str


class ProfileOut(BaseModel):
    """User-facing browser profile — a completed guided-login session that captured a profile."""

    model_config = {"from_attributes": True}

    id: str
    portal_name: str
    profile_ref: str
    credential_id: str | None = None
    created_at: datetime


class BrowserProfileLeaseOut(BaseModel):
    """Encrypted profile lease returned only to an authenticated account runtime."""

    profile_ref: str
    account_id: str
    encrypted_bundle_b64: str
    checksum_sha256: str
    size_bytes: int
    key_version: str


class BrowserProfileSnapshotIn(BaseModel):
    """Opaque encrypted profile snapshot saved by a runtime after a browser run.

    The backend validates bytes and metadata only; the encryption key remains
    runtime-local and is intentionally never accepted here.
    """

    encrypted_blob_b64: str = Field(
        ..., min_length=1,
        validation_alias=AliasChoices("encrypted_blob_b64", "encrypted_bundle_b64"),
    )
    sha256: str = Field(..., min_length=64, max_length=64)
    size: int = Field(..., ge=1)
    encrypted: bool
    key_version: str = Field(default="runtime-local", min_length=1, max_length=120)
