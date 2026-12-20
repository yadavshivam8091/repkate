"""Workflow version table — the versioned content ("metadata") of a workflow. A workflow (identity) has many versions; exactly one is ``active`` at a time"""

from __future__ import annotations

from sqlalchemy import ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonObject


class WorkflowVersion(Base, IdMixin, TimestampMixin):
    __tablename__ = "workflow_version"
    __table_args__ = (
        UniqueConstraint("workflow_id", "version", name="uq_workflow_version_workflow_version"),
        Index("ix_workflow_version_workflow", "workflow_id"),
        # Invariant (defense-in-depth): at most ONE live + ONE draft version per
        # workflow. Previous (superseded) versions are unconstrained (0..N).
        Index(
            "uq_workflow_version_one_active",
            "workflow_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "uq_workflow_version_one_draft",
            "workflow_id",
            unique=True,
            postgresql_where=text("status = 'draft'"),
        ),
    )

    workflow_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("workflow.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    #: draft | active | superseded
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    created_by_user_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: Lineage — the version this one was edited from (NULL for the first version).
    #: Forward-only history (revert = a new version cloning an ancestor).
    parent_version_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: SHA-256 of the canonical workflow_json — dedup (skip a no-op edit) + the base
    #: guard for STATE_DELTA (FE detects divergence). Empty for legacy rows.
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    #: The full WorkflowDocument (definition + requirements manifest) for this version.
    workflow_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
