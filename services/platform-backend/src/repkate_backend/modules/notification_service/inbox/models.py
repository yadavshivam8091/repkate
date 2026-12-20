"""``account_notification`` — the in-app inbox behind the bell. Deliberately NOT the ``notification`` table beside it: that one is a delivery"""


from __future__ import annotations

import enum
from datetime import datetime
from typing import Final

from sqlalchemy import DateTime, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin

INBOX_API_PREFIX: Final[str] = "/api/v1/notifications/inbox"
INBOX_API_TAG: Final[str] = "notifications-inbox"


class NotificationSeverity(enum.StrEnum):
    """What the item means, which is also how the UI groups and badges it."""

    #: A run is stopped until a human answers. Resolves or expires.
    action_required = "action_required"
    #: Something broke. Needs attention, blocks nothing.
    failure = "failure"
    #: Informational.
    success = "success"
    #: Billing, invitations, security.
    account = "account"


class AccountNotification(Base, IdMixin, TimestampMixin):
    __tablename__ = "account_notification"
    __table_args__ = (
        # The only read path: this account's feed, newest first, unread first.
        Index(
            "ix_account_notification_feed",
            "account_id",
            "read_at",
            "last_occurred_at",
        ),
        # Collapsing: one open row per repeating cause. Partial so a resolved
        # item never blocks the next occurrence from creating a fresh row.
        Index(
            "ix_account_notification_collapse",
            "account_id",
            "collapse_key",
            unique=True,
            postgresql_where=text("read_at IS NULL AND collapse_key IS NOT NULL"),
        ),
    )

    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: Dotted event name, e.g. "run.failed" — drives copy and routing policy.
    kind: Mapped[str] = mapped_column(String(60), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Pointer to the thing this is about, so the card can deep-link and read
    #: live state instead of trusting a copy made when it was created.
    entity_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: Repeats of the same cause merge into one row instead of flooding the bell.
    collapse_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    last_occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: action_required only: when the underlying gate lapses. A past expiry
    #: means the card is stale and must stop inviting a click.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
