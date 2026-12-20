"""``workflow_run`` — the lean, version-pinned run row. One row per execution of a workflow's live version. Kept deliberately small (status"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class WorkflowRun(Base, IdMixin, TimestampMixin):
    __tablename__ = "workflow_run"
    __table_args__ = (
        # End-to-end dedupe: a trigger (cron occurrence / manual click) maps to one run.
        UniqueConstraint("idempotency_key", name="uq_workflow_run_idempotency_key"),
        # The skip-if-running check: is there a queued/running run for this workflow?
        Index("ix_workflow_run_workflow_status", "workflow_id", "status"),
        Index("ix_workflow_run_account_id", "account_id"),
        # Listing: a workflow's runs, newest first.
        Index("ix_workflow_run_workflow_created", "workflow_id", "created_at"),
    )

    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    workflow_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: The pinned live version this run executes (NULL only for legacy/edge rows).
    workflow_version_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: queued | running | completed | failed | cancelled | skipped (see RunStatus).
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    #: manual | schedule | ... (see RunTriggerSource).
    trigger_source: Mapped[str] = mapped_column(String(20), nullable=False)
    #: The user who triggered a manual run (NULL for schedule/system triggers).
    triggered_by_user_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: The runtime the run executed on (assigned at ensure-runtime).
    runtime_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: Chat session this run streams into (NULL for unattended scheduled runs).
    session_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    ref_id: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    #: Queued-run deadline: a run still ``queued`` (never claimed by a container)
    #: past this instant is EXPIRED by the reconciler (→ failed,
    #: ``runtime_never_available``). Set at trigger from ``run_queue_ttl_sec``;
    #: NULL once the run starts (or when TTL is disabled) — only never-started
    #: queued runs are governed by it.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Cheap list rendering — set at terminal update (ended_at - started_at).
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: Short failure reason for list views; the deep error_json stays in metadata.
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Highest domain-event sequence seen (FE: snapshot → subscribe after seq).
    latest_event_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
