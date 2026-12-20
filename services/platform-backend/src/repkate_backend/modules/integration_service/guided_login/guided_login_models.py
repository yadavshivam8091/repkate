"""Connect ORM models — guided login sessions."""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class SessionStatus(enum.StrEnum):
    pending = "pending"
    active = "active"
    completed = "completed"
    expired = "expired"
    failed = "failed"


class ConnectSession(Base, IdMixin, TimestampMixin):
    """A short-lived guided-login session for capturing a portal credential."""

    __tablename__ = "connect_session"

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    credential_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("credential_ref.id", ondelete="SET NULL"),
        nullable=True,
    )
    portal_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    credential_name: Mapped[str] = mapped_column(String(200), nullable=False)
    session_token: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    status: Mapped[SessionStatus] = mapped_column(
        SAEnum(
            SessionStatus,
            name="session_status_enum",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
        default=SessionStatus.pending,
        server_default="pending",
        index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    profile_ref: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        nullable=True,
        unique=True,
        index=True,
    )
    profile_storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    profile_checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    profile_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    profile_key_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    takeover_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    takeover_closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
