"""add catalog connection specs and generic connector lifecycle state

Revision ID: a1c7e4b8d902
Revises: f6a8c2d4e901
Create Date: 2026-07-10 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a1c7e4b8d902"
down_revision: str | Sequence[str] | None = "f6a8c2d4e901"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runtime_capability_catalog",
        sa.Column("connection_spec", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_table(
        "connector_connection",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("connector", sa.String(length=120), nullable=False),
        sa.Column("provider", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("credential_id", sa.String(length=80), nullable=True),
        sa.Column("validated", sa.Boolean(), nullable=False),
        sa.Column("validation_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["credential_id"], ["credential_ref.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "connector", name="uq_connector_connection"),
    )
    op.create_table(
        "oauth_connection_state",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("connector", sa.String(length=120), nullable=False),
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("state_hash"),
    )
    op.create_index("ix_oauth_connection_state_account_id", "oauth_connection_state", ["account_id"], unique=False)
    op.create_index("ix_oauth_connection_state_expires_at", "oauth_connection_state", ["expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_oauth_connection_state_expires_at", table_name="oauth_connection_state")
    op.drop_index("ix_oauth_connection_state_account_id", table_name="oauth_connection_state")
    op.drop_table("oauth_connection_state")
    op.drop_table("connector_connection")
    op.drop_column("runtime_capability_catalog", "connection_spec")
