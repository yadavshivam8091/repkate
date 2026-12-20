"""Workflow access-control ORM table + its access-level vocabulary. The ``WorkflowVisibility`` / ``WorkflowAccessLevel`` vocabulary now lives in identity"""

from __future__ import annotations

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.user_service.authz.access import (
    AccessLevel as WorkflowAccessLevel,
)
from repkate_backend.modules.user_service.authz.access import (
    Visibility as WorkflowVisibility,
)

__all__ = ["WorkflowAccess", "WorkflowAccessLevel", "WorkflowVisibility"]


class WorkflowAccess(Base, IdMixin, TimestampMixin):
    """Explicit member access for restricted or elevated workflow access."""

    __tablename__ = "workflow_access"
    __table_args__ = (
        UniqueConstraint("workflow_id", "membership_id", name="uq_workflow_access_member"),
    )

    workflow_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("workflow.id", ondelete="CASCADE"),
        nullable=False,
    )
    membership_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False, index=True)
    access_level: Mapped[WorkflowAccessLevel] = mapped_column(
        SAEnum(
            WorkflowAccessLevel,
            name="workflow_access_level_enum",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
    )
