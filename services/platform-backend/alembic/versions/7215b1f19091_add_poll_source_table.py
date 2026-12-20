"""add poll_source table

The SQL contract between this backend and the execution engine's poller. The
backend owns the table and writes rows at publish; the poller only claims due
rows and advances their cursor. Mirrors ``docs/poll-source-contract.sql`` in the
engine repo.

Hand-trimmed from autogenerate, which also picked up unrelated pre-existing drift
between the models and the live database. Only poll_source belongs in this revision.

Revision ID: 7215b1f19091
Revises: e4c7b219af86
Create Date: 2026-08-03 00:04:58.263425
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7215b1f19091"
down_revision: str | Sequence[str] | None = "e4c7b219af86"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "poll_source",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("workflow_id", sa.String(length=80), nullable=False),
        sa.Column("workflow_version_id", sa.String(length=80), nullable=False),
        sa.Column("capability_ref", sa.String(length=240), nullable=False),
        sa.Column("connection_id", sa.String(length=80), nullable=True),
        sa.Column("cursor", sa.Text(), nullable=True),
        sa.Column("interval_sec", sa.Integer(), server_default=sa.text("900"), nullable=False),
        sa.Column(
            "next_poll_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("consecutive_empty", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("dedupe_key_path", sa.Text(), server_default=sa.text("'id'"), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False
        ),
        sa.Column("case_key_path", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_poll_source")),
    )
    # Partial: the claim query only ever looks at active sources.
    op.create_index(
        "poll_source_due_idx",
        "poll_source",
        ["next_poll_at"],
        unique=False,
        postgresql_where=sa.text("status = 'active'"),
    )
    # One source per workflow trigger, so republish upserts rather than duplicating.
    op.create_index(
        "poll_source_workflow_capability_idx",
        "poll_source",
        ["workflow_id", "capability_ref"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("poll_source_workflow_capability_idx", table_name="poll_source")
    op.drop_index(
        "poll_source_due_idx",
        table_name="poll_source",
        postgresql_where=sa.text("status = 'active'"),
    )
    op.drop_table("poll_source")
