"""Credential vault request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from .model import CredentialType


class CredentialCreate(BaseModel):
    """Create a new credential ref. ``secret`` is the plaintext — never stored."""

    name: str = Field(..., min_length=1, max_length=200)
    credential_type: CredentialType
    # Raw secret value — encrypted immediately; not persisted in this form.
    secret: str = Field(..., min_length=1, description="Plaintext secret — encrypted on write")


class CredentialOut(BaseModel):
    """Credential reference returned to callers — no secret material."""

    model_config = {"from_attributes": True}

    id: str
    account_id: str
    name: str
    credential_type: CredentialType
    key_version: str
    last_rotated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CredentialSecretUpdate(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=80)
    secret: str = Field(min_length=1)


class CredentialBindingCreate(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=80)


class CredentialBindingOut(BaseModel):
    model_config = {"from_attributes": True}

    id: str
    account_id: str
    workflow_id: str
    credential_id: str
    is_active: bool
    created_at: datetime
