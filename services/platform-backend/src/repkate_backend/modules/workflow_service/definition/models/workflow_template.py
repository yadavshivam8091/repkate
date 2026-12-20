"""Workflow template table — high-level, parameterized workflow blueprint. The orchestration-era template: a self-contained ``workflow_json`` (capabilities"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, validates

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonObject


class WorkflowTemplate(Base, IdMixin, TimestampMixin):
    __tablename__ = "workflow_template"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_workflow_template_slug"),
        Index("ix_workflow_template_slug", "slug"),
        # The gallery filters by category on every page load; a JSONB key lookup
        # cannot use an index the way a column can.
        Index("ix_workflow_template_category", "category"),
    )

    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: What job this does, from the fixed taxonomy the gallery renders tabs from
    #: (tax · accounting · payments · sales · logistics · customer · people ·
    #: compliance · operations). A column, not a metadata_json key, because it
    #: is the primary filter.
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="operations")
    #: workflow | agent_workflow — DERIVED from ``workflow_json``'s
    #: ``schemaVersion`` by ``kinds.resolve``, never authored. A column, not a
    #: metadata_json key, for the same reason ``category`` is one: it is a
    #: primary filter.
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="workflow")
    version: Mapped[str] = mapped_column(String(50), nullable=False, default="1.0.0")
    #: active | draft | deprecated
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    #: curated | derived
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="curated")
    #: High-level parameterized WorkflowDocument (the composer's template_id path).
    workflow_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    portals_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    metadata_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: Frozen app spec authored offline for this template: {app, section,
    #: transformer}. Present ⇒ installing is a copy, never an LLM call.
    app_spec_json: Mapped[JsonObject | None] = mapped_column(JSONB, nullable=True)
    #: null = platform-curated; set = user-saved template.
    account_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)

    #: Last kind derived from an assigned document. Empty until one is assigned
    #: — a row loaded from the DB falls back to reading its stored document.
    _document_kind = ""

    @validates("workflow_json", "kind")
    def _kind_follows_document(self, key: str, value: Any) -> Any:
        """``kind`` is what the document says it is, whichever is set first.

        Both attributes are validated so no assignment order can leave the two
        disagreeing: writing the document restamps the column, and writing the
        column is ignored in favour of the document.
        """
        # Imported here, not at module scope: `kinds` reaches this package back.
        from repkate_backend.modules.workflow_service.kinds import resolve

        if key == "kind":
            return self._document_kind or resolve(self.workflow_json or {}).row_kind
        self._document_kind = resolve(value or {}).row_kind
        self.kind = self._document_kind
        return value
