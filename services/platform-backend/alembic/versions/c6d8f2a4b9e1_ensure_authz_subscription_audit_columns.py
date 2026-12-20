"""ensure authz and subscription audit columns

Revision ID: c6d8f2a4b9e1
Revises: b9e4d1a7c3f2
Create Date: 2026-06-28 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "c6d8f2a4b9e1"
down_revision: str | Sequence[str] | None = "b9e4d1a7c3f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AUDITED_TABLES: tuple[str, ...] = (
    "permission",
    "role",
    "role_permission",
    "membership_role",
    "plan",
    "plan_feature",
    "account_subscription",
    "account_usage_limit",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    table_names = set(inspector.get_table_names())
    for table in AUDITED_TABLES:
        if table not in table_names:
            continue
        columns = {column["name"] for column in inspector.get_columns(table)}
        if "created_by" not in columns:
            op.add_column(table, sa.Column("created_by", sa.String(length=80), nullable=True))
        if "updated_by" not in columns:
            op.add_column(table, sa.Column("updated_by", sa.String(length=80), nullable=True))


def downgrade() -> None:
    # This migration repairs drifted schemas. Do not drop audit columns on downgrade;
    # the model and the audit listener expect them.
    pass
