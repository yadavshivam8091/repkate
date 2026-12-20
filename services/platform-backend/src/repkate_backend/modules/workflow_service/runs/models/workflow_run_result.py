"""``workflow_run_result`` — the deep, 1:1 companion to ``workflow_run``. What the run produced: the inputs it ran with, artifact REFERENCES into object"""

from __future__ import annotations

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonObject


class WorkflowRunResult(Base, IdMixin, TimestampMixin):
    __tablename__ = "workflow_run_result"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_workflow_run_result_run_id"),
    )

    run_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("workflow_run.id", ondelete="CASCADE"),
        nullable=False,
    )
    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: The inputs the run was triggered with.
    input_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: Produced artifacts as references (download-first): [{kind, label, storage_ref, ...}].
    outputs_json: Mapped[list[JsonObject]] = mapped_column(JSONB, nullable=False, default=list)
    #: Compact run summary (counts, status detail) for the detail view.
    summary_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: Structured error detail when the run failed (NULL otherwise).
    error_json: Mapped[JsonObject | None] = mapped_column(JSONB, nullable=True)
