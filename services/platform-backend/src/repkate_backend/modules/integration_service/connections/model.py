"""Durable state owned by the generic connection engine."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class ConnectorConnection(Base, IdMixin, TimestampMixin):
    __tablename__ = "connector_connection"
    __table_args__ = (UniqueConstraint("account_id", "connector", name="uq_connector_connection"),)

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=False
    )
    connector: Mapped[str] = mapped_column(String(120), nullable=False)
    provider: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="connected")
    credential_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("credential_ref.id", ondelete="SET NULL"), nullable=True
    )
    validated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class OAuthConnectionState(Base, IdMixin):
    __tablename__ = "oauth_connection_state"

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    connector: Mapped[str] = mapped_column(String(120), nullable=False)
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
