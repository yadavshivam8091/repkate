"""``poll_source`` — the SQL contract between this backend and the execution engine's poller."""


from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class PollSource(Base, IdMixin, TimestampMixin):
    __tablename__ = "poll_source"
    __table_args__ = (
        # The claim query filters on status and orders by next_poll_at; partial so
        # paused sources cost nothing as the table grows.
        Index(
            "poll_source_due_idx",
            "next_poll_at",
            postgresql_where=text("status = 'active'"),
        ),
        # One source per workflow trigger, so republish upserts instead of
        # accumulating duplicates that poll the same provider N times.
        Index(
            "poll_source_workflow_capability_idx",
            "workflow_id",
            "capability_ref",
            unique=True,
        ),
    )

    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    workflow_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: Pinned at publish: a poll starts the version it was configured for, never
    #: whatever happens to be live when it fires.
    workflow_version_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: Passed straight to the connector service, which decides how to page it.
    capability_ref: Mapped[str] = mapped_column(String(240), nullable=False)
    connection_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: Opaque to the poller: a page token for one provider, a timestamp for another.
    cursor: Mapped[str | None] = mapped_column(Text, nullable=True)
    interval_sec: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("900"))
    next_poll_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    #: Most polls find nothing; this drives the backoff that quiets idle sources.
    consecutive_empty: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    #: Where in a record to find its identity, so a re-poll starts no second run.
    dedupe_key_path: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'id'")
    )
    case_key_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: active | paused
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
