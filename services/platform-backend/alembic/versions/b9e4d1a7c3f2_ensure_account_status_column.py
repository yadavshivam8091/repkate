"""ensure account status column

Revision ID: b9e4d1a7c3f2
Revises: a7c2f4d9e831
Create Date: 2026-06-28 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "b9e4d1a7c3f2"
down_revision: str | Sequence[str] | None = "a7c2f4d9e831"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    account_columns = {column["name"] for column in inspector.get_columns("account")}
    if "status" not in account_columns:
        op.add_column(
            "account",
            sa.Column("status", sa.String(length=18), server_default="active", nullable=False),
        )

    account_indexes = {index["name"] for index in inspector.get_indexes("account")}
    if "ix_account_status" not in account_indexes:
        op.create_index(op.f("ix_account_status"), "account", ["status"], unique=False)


def downgrade() -> None:
    # The original lifecycle migration owns account.status. This repair migration
    # only fills drifted databases, so downgrade intentionally leaves it in place.
    pass
