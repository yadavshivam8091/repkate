"""``workflow_activity_event`` — the authoring/edit log, event-wise rows. Who changed what while a version was being authored: step added/edited/removed,"""

from __future__ import annotations

from sqlalchemy import BigInteger, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonObject


class WorkflowActivityEvent(Base, IdMixin, TimestampMixin):
    __tablename__ = "workflow_activity_event"
    __table_args__ = (
        # Timeline reads: a workflow's authoring events in order.
        Index("ix_workflow_activity_event_workflow_seq", "workflow_id", "sequence"),
        # Retention: delete a superseded version's rows by version id.
        Index("ix_workflow_activity_event_version", "workflow_version_id"),
    )

    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    workflow_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: Null for workflow-level events (created/renamed) — those outlive versions.
    workflow_version_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    #: Per-workflow monotonic ordering (authoring plane only).
    sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    origin_session_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
