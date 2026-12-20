"""Notification domain types: enums, ORM models, and domain exceptions."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any, Final

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.core.exceptions import ConflictError, NotFoundError
from repkate_backend.db.base import Base, IdMixin, TimestampMixin

# ---------------------------------------------------------------------------
# Constants & enums
# ---------------------------------------------------------------------------

API_PREFIX: Final[str] = "/api/v1/notifications"
API_TAG: Final[str] = "notifications"

MAX_DELIVERY_ATTEMPTS: Final[int] = 3
RETRY_BASE_DELAY_SECONDS: Final[int] = 30
RETRY_MAX_DELAY_SECONDS: Final[int] = 300
MAX_SANITIZED_ERROR_LENGTH: Final[int] = 500


class NotificationChannel(enum.StrEnum):
    """Platform-owned outbound channels supported by the V1 contract."""

    email = "email"
    slack = "slack"
    whatsapp = "whatsapp"
    sms = "sms"


class NotificationDeliveryStatus(enum.StrEnum):
    """Durable notification delivery lifecycle."""

    queued = "queued"
    sending = "sending"
    delivered = "delivered"
    retrying = "retrying"
    failed = "failed"


# ---------------------------------------------------------------------------
# Domain exceptions
# ---------------------------------------------------------------------------

class NotificationNotFoundError(NotFoundError):
    """Raised when an account cannot access a notification delivery."""


class NotificationRetryNotAllowedError(ConflictError):
    """Raised when a delivery is not eligible for another attempt."""


class NotificationProviderError(Exception):
    """Safe provider failure contract consumed by the notification service.

    Adapters must supply a stable code and a message safe to persist and expose.
    Raw provider responses, credentials, and request bodies must not be attached.
    """

    def __init__(
        self,
        error_code: str,
        safe_message: str,
        *,
        retryable: bool,
    ) -> None:
        super().__init__(safe_message)
        self.error_code = error_code
        self.safe_message = safe_message
        self.retryable = retryable


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _enum_values(enum_cls: type[enum.StrEnum]) -> list[str]:
    return [member.value for member in enum_cls]


# ---------------------------------------------------------------------------
# ORM models
# ---------------------------------------------------------------------------

class NotificationDelivery(Base, IdMixin, TimestampMixin):
    """A platform-owned outbound delivery, deduplicated within an account."""

    __tablename__ = "notification"
    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "idempotency_key",
            name="uq_notification_account_idem",
        ),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # No FK — the run/invocation table is V2 (runtime). Kept as a soft reference.
    workflow_run_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        nullable=True,
        index=True,
    )
    channel: Mapped[NotificationChannel] = mapped_column(
        SAEnum(
            NotificationChannel,
            name="notification_channel_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        index=True,
    )
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    template_key: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    workflow_output_ids_json: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[NotificationDeliveryStatus] = mapped_column(
        SAEnum(
            NotificationDeliveryStatus,
            name="notification_delivery_status_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        index=True,
    )
    provider_message_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    failed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    attempts: Mapped[list[NotificationDeliveryAttempt]] = relationship(
        back_populates="delivery",
        cascade="all, delete-orphan",
        order_by="NotificationDeliveryAttempt.attempt_number",
    )


class NotificationDeliveryAttempt(Base, IdMixin, TimestampMixin):
    """One provider call made for a notification delivery."""

    __tablename__ = "notification_delivery_attempt"
    __table_args__ = (
        UniqueConstraint(
            "notification_id",
            "attempt_number",
            name="uq_notification_attempt_number",
        ),
    )

    notification_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("notification.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[NotificationDeliveryStatus] = mapped_column(
        SAEnum(
            NotificationDeliveryStatus,
            name="notification_attempt_status_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        index=True,
    )
    provider_message_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    retryable: Mapped[bool] = mapped_column(nullable=False, default=False)
    error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    delivery: Mapped[NotificationDelivery] = relationship(back_populates="attempts")
