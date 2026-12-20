"""Declarative base, shared metadata, and common ORM mixins. Every module's models subclass :class:`Base` and typically mix in"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, MetaData, String, event, func
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from repkate_backend.common.audit_context import get_actor
from repkate_backend.common.ids import ID_MAX_LENGTH

if TYPE_CHECKING:
    from sqlalchemy.orm import UOWTransaction

# Consistent constraint naming → clean, reversible Alembic migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    """Shared declarative base for all module models."""

    metadata = metadata


class IdMixin:
    """String primary key holding a typed, prefixed id (see ``common.ids``)."""

    id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), primary_key=True)


class AuditMixin:
    """*Who* audit — actor responsible for a row's creation / last change.

    ``created_by`` / ``updated_by`` hold either a user id (``"usr_..."``) or a
    system sentinel (``"system:scheduler"`` …). They are intentionally NOT foreign
    keys to ``user.id`` because automated work has no user. The values are stamped
    automatically by the ``before_flush`` listener from the ambient audit actor, so
    services never thread an actor argument through by hand.

    Most tables get this transitively via :class:`TimestampMixin`. Append-only
    tables that omit ``updated_at`` (e.g. immutable ledgers) mix it in directly.
    """

    created_by: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)


class TimestampMixin(AuditMixin):
    """Full audit trail — *when* (server-managed) + *who* (via :class:`AuditMixin`)."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


@event.listens_for(Session, "before_flush")
def _stamp_audit_actor(
    session: Session, flush_context: UOWTransaction, instances: object
) -> None:
    """Stamp ``created_by`` / ``updated_by`` on audited rows from the audit actor.

    New rows get both columns set (unless ``created_by`` was already provided);
    modified rows get ``updated_by`` refreshed. No-ops when no actor is bound.
    """
    actor = get_actor()
    if actor is None:
        return
    for obj in session.new:
        if isinstance(obj, AuditMixin):
            if obj.created_by is None:
                obj.created_by = actor
            obj.updated_by = actor
    for obj in session.dirty:
        if isinstance(obj, AuditMixin) and session.is_modified(
            obj, include_collections=False
        ):
            obj.updated_by = actor
