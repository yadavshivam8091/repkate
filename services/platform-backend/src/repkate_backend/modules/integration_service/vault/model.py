"""Credential vault ORM models — credential references (never raw secrets). ``CredentialType`` is a plain display/filter tag, not a per-type class: the vault"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class CredentialType(enum.StrEnum):
    portal = "portal"  # Username/password for a web portal (GST, bank, etc.)
    api_key = "api_key"  # Single API key or bearer token
    basic_auth = "basic_auth"  # Two-field: {"username": "...", "password": "..."}
    oauth_token = "oauth_token"  # OAuth access/refresh token pair


class CredentialRef(Base, IdMixin, TimestampMixin):
    """A pointer to an encrypted secret; the raw value lives in the secrets backend.

    Only the opaque ``ciphertext_ref`` is stored here — the DB never contains
    plaintext credentials. The secrets adapter encrypts on write and decrypts
    on read using a managed key identified by ``key_version``.

    NOTE: ``platform_credential`` (admin-managed, account-independent secrets)
    is a second, still-separate store today — unifying it here needs its own
    migration + data move, deliberately NOT done in this pass (not yet
    explicitly approved). See ``platform_credential/`` — untouched.
    """

    __tablename__ = "credential_ref"

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    credential_type: Mapped[CredentialType] = mapped_column(
        SAEnum(
            CredentialType,
            name="credential_type_enum",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
    )
    # Opaque ref returned by the secrets adapter — never the plaintext value.
    ciphertext_ref: Mapped[str] = mapped_column(Text, nullable=False)
    # Key version tag used for rotation tracking (e.g. "env:1").
    key_version: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    last_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowCredentialBinding(Base, IdMixin, TimestampMixin):
    """Explicit lifecycle-safe binding between a workflow and credential."""

    __tablename__ = "workflow_credential_binding"
    __table_args__ = (
        UniqueConstraint(
            "workflow_id", "credential_id", name="uq_workflow_credential_binding"
        ),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=False
    )
    workflow_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("workflow.id", ondelete="CASCADE"), nullable=False
    )
    credential_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("credential_ref.id", ondelete="RESTRICT"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
