"""Generic confidence record — one trust score per (namespace, subject_key). Domain-agnostic: the service stores an opaque ``subject_key`` inside a"""

from __future__ import annotations

from sqlalchemy import Float, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonObject


class ConfidenceRecord(Base, IdMixin, TimestampMixin):
    __tablename__ = "confidence_record"
    __table_args__ = (
        UniqueConstraint("namespace", "subject_key", name="uq_confidence_namespace_subject"),
        Index("ix_confidence_namespace", "namespace"),
    )

    namespace: Mapped[str] = mapped_column(String(80), nullable=False)
    subject_key: Mapped[str] = mapped_column(String(500), nullable=False)
    successes: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    failures: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    last_outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    dimensions_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: null = global (the default for recipe confidence); set for account-scoped subjects.
    account_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
