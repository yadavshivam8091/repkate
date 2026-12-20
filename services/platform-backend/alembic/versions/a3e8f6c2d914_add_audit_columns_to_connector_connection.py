"""add audit columns to connector_connection

Revision ID: a3e8f6c2d914
Revises: f7c3a9d1e602
Create Date: 2026-07-15 19:10:00.000000

connector_connection's model uses TimestampMixin (created_by/updated_by via
AuditMixin), but the table was never migrated for those two columns — every
read raised UndefinedColumnError, breaking all runtime connection-status and
connect/refresh flows.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3e8f6c2d914"
down_revision: str | Sequence[str] | None = "f7c3a9d1e602"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ID_MAX_LENGTH = 80


def upgrade() -> None:
    op.add_column(
        "connector_connection",
        sa.Column("created_by", sa.String(length=ID_MAX_LENGTH), nullable=True),
    )
    op.add_column(
        "connector_connection",
        sa.Column("updated_by", sa.String(length=ID_MAX_LENGTH), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("connector_connection", "updated_by")
    op.drop_column("connector_connection", "created_by")
