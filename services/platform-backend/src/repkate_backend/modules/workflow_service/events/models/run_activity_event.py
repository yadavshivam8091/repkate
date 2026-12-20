"""``run_activity_event`` — one run's activity log, event-wise rows. The play-by-play per run (``run.started``, ``run.step.*``, ``run.completed`` …):"""

from __future__ import annotations

from sqlalchemy import BigInteger, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonObject


class RunActivityEvent(Base, IdMixin, TimestampMixin):
    __tablename__ = "run_activity_event"
    __table_args__ = (
        # The hot path: one run's events in order (catch-up read + activity list),
        # and the retention delete-by-run key.
        Index("ix_run_activity_event_run_seq", "run_id", "sequence"),
        Index("ix_run_activity_event_workflow", "workflow_id"),
        Index("ix_run_activity_event_heal_lookup", "portal", "action", "created_at"),
        Index(
            "uq_run_activity_event_event_key",
            "event_key",
            unique=True,
            postgresql_where=text("event_key IS NOT NULL"),
        ),
    )

    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    workflow_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    workflow_version_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    run_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    step_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    #: Runtime's deterministic event key; makes bus delivery replay-safe.
    event_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    #: Extracted only for browser-heal queries; the complete untrusted proposal is payload_json.
    portal: Mapped[str | None] = mapped_column(String(120), nullable=True)
    action: Mapped[str | None] = mapped_column(String(160), nullable=True)
    #: Per-RUN monotonic ordering (the FE resume cursor is run-scoped).
    sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    origin_session_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: The chat tool call that started the run (the chat-bridge filter key).
    origin_tool_call_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
