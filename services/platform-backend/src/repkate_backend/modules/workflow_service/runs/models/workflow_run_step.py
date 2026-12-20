"""``workflow_run_step`` — the run's current per-step scoreboard. One row per (run, step): the latest/final status only, NOT history (that's"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonObject


class WorkflowRunStep(Base, IdMixin, TimestampMixin):
    __tablename__ = "workflow_run_step"
    __table_args__ = (
        UniqueConstraint("run_id", "step_id", name="uq_workflow_run_step_run_step"),
        Index("ix_workflow_run_step_run", "run_id"),
    )

    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    workflow_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    workflow_version_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), nullable=True
    )
    run_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    step_id: Mapped[str] = mapped_column(String(200), nullable=False)
    step_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    step_label: Mapped[str | None] = mapped_column(String(300), nullable=True)
    step_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    #: pending | running | waiting | completed | failed | skipped
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_summary_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    output_summary_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_event_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
