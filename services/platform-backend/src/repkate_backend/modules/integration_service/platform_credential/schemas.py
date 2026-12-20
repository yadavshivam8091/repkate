"""Platform credential request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from .models import PlatformCredentialType


class PlatformCredentialOut(BaseModel):
    """Platform credential returned to admins — no secret material."""

    model_config = {"from_attributes": True}

    id: str
    name: str
    provider_ref: str
    credential_type: PlatformCredentialType
    key_version: str
    description: str
    enabled: bool
    created_at: datetime
    updated_at: datetime


class PlatformCredentialCreate(BaseModel):
    """Create or replace a platform credential. ``secret`` is plaintext."""

    name: str = Field(..., min_length=1, max_length=200)
    provider_ref: str = Field(..., min_length=1, max_length=200)
    credential_type: PlatformCredentialType
    secret: str = Field(..., min_length=1, description="Plaintext secret encrypted on write")
    description: str = ""
