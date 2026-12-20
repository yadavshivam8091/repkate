"""Durable user interaction model."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class UserInteractionType(enum.StrEnum):
    compose_workflow = "compose_workflow"
    missing_requirements = "missing_requirements"
    guided_login = "guided_login"
    approval = "approval"
    runtime_user_input = "runtime_user_input"
    otp = "otp"
    credential_request = "credential_request"
    browser_takeover = "browser_takeover"


class UserInteractionStatus(enum.StrEnum):
    pending = "pending"
    completed = "completed"
    submitted = "submitted"
    cancelled = "cancelled"
    expired = "expired"


class UserInteraction(Base, IdMixin, TimestampMixin):
    """One account-scoped action waiting for user or runtime progress."""

    __tablename__ = "user_interaction"
    __table_args__ = (
        Index(
            "ix_user_interaction_account_status_created",
            "account_id",
            "status",
            "created_at",
        ),
        Index("ix_user_interaction_run_id", "run_id"),
        Index(
            "uq_user_interaction_interaction_key",
            "interaction_key",
            unique=True,
            postgresql_where=text("interaction_key IS NOT NULL"),
        ),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("user.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    interaction_type: Mapped[UserInteractionType] = mapped_column(
        SAEnum(UserInteractionType, native_enum=False),
        nullable=False,
        index=True,
    )
    source_ref: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    #: Runtime-owned interaction identity.  It is nullable for the older user/API cards.
    interaction_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    op_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    protocol: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[UserInteractionStatus] = mapped_column(
        SAEnum(UserInteractionStatus, native_enum=False),
        nullable=False,
        default=UserInteractionStatus.pending,
        server_default=UserInteractionStatus.pending.value,
        index=True,
    )
    prompt_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    context_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    agui_interrupt_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    required_refs_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    output_bindings_json: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    response_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    side_effecting: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    parent_run_class: Mapped[str | None] = mapped_column(String(40), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
