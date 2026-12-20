"""Workflow table — the durable workflow *identity* an orchestration job builds. Holds identity + live state only; the versioned ``workflow_json`` content lives in"""

from __future__ import annotations

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonValue

from .access import WorkflowVisibility


class Workflow(Base, IdMixin, TimestampMixin):
    __tablename__ = "workflow"
    __table_args__ = (
        Index("ix_workflow_account", "account_id"),
        # GIN index for reverse lookup: resource_refs @> '["credential_ref:whatsapp"]'
        Index("ix_workflow_resource_refs", "resource_refs", postgresql_using="gin"),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    #: who may see/run/edit the workflow — read by authz_service.
    visibility: Mapped[WorkflowVisibility] = mapped_column(
        SAEnum(
            WorkflowVisibility,
            name="workflow_visibility_enum",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
        default=WorkflowVisibility.private,
        server_default="private",
    )
    #: workflow | agent_workflow — what kind of thing this row IS. The two share the
    #: table, the versions and the authoring turn; only the authored shape differs.
    kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default="workflow", server_default="workflow"
    )
    #: draft | active | paused | archived
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    #: Optional source template (the new workflow_template, not the legacy chain).
    workflow_template_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: The LIVE version (provisioned/running). Null until the first deploy. Coexists with
    #: ``draft_version_id`` so a live workflow keeps running while a new draft is authored.
    active_version_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: The in-progress DRAFT version being authored. Null when there is no pending draft.
    #: At most one draft per workflow (the #10 single-editor lock guards draft editing).
    draft_version_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: Flat refs/tools of the active version (e.g. ["credential_ref:whatsapp","portal:gst"]).
    resource_refs: Mapped[list[JsonValue]] = mapped_column(JSONB, nullable=False, default=list)
