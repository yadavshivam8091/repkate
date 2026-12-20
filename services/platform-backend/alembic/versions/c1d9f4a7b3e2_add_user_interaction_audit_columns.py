"""add audit columns to user_interaction

The ``user_interaction`` table predates the ``AuditMixin`` (created_by/updated_by)
being folded into the shared ``TimestampMixin``; every other audited table has the
columns but this one was never migrated, so any ORM load of a UserInteraction row
(e.g. the compose HITL resume via complete_for_source) raised UndefinedColumnError.

Revision ID: c1d9f4a7b3e2
Revises: b8e3d1c7f4a2
Create Date: 2026-07-03 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1d9f4a7b3e2"
down_revision: str | Sequence[str] | None = "b8e3d1c7f4a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_interaction",
        sa.Column("created_by", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "user_interaction",
        sa.Column("updated_by", sa.String(length=80), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_interaction", "updated_by")
    op.drop_column("user_interaction", "created_by")
