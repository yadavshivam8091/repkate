"""add immutable runtime capability catalog and sync log

Revision ID: f6a8c2d4e901
Revises: c1d9f4a7b3e2
Create Date: 2026-07-09 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f6a8c2d4e901"
down_revision: str | Sequence[str] | None = "c1d9f4a7b3e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "runtime_capability_catalog",
        sa.Column("capability_ref", sa.String(length=240), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("capability", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("provider", sa.String(length=120), nullable=False),
        sa.Column("connector", sa.String(length=120), nullable=False),
        sa.Column("action", sa.String(length=120), nullable=False),
        sa.Column("runner", sa.String(length=40), nullable=False),
        sa.Column("executor", sa.String(length=160), nullable=False),
        sa.Column("executor_version", sa.String(length=40), nullable=False),
        sa.Column("connection", sa.String(length=40), nullable=False),
        sa.Column("side_effecting", sa.Boolean(), nullable=False),
        sa.Column("has_verifier", sa.Boolean(), nullable=False),
        sa.Column(
            "input_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "output_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "lifecycle", sa.String(length=20), server_default="supported", nullable=False
        ),
        sa.Column("is_default", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("safety", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("tags", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("canonical_entry_json", sa.Text(), nullable=False),
        sa.Column(
            "present_in_latest_image",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=_NOW,
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=_NOW,
            nullable=False,
        ),
        sa.Column("last_seen_image_ref", sa.String(length=1000), nullable=False),
        sa.PrimaryKeyConstraint(
            "capability_ref",
            "version",
            name=op.f("pk_runtime_capability_catalog"),
        ),
    )
    op.create_index(
        "ix_runtime_capability_catalog_latest",
        "runtime_capability_catalog",
        ["present_in_latest_image", "lifecycle", "is_default"],
        unique=False,
    )

    op.create_table(
        "runtime_capability_sync_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("image_ref", sa.String(length=1000), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("runtime_version", sa.String(length=80), nullable=False),
        sa.Column("map_version", sa.String(length=40), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=_NOW,
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runtime_capability_sync_log")),
    )
    op.create_index(
        op.f("ix_runtime_capability_sync_log_digest"),
        "runtime_capability_sync_log",
        ["digest"],
        unique=False,
    )
    op.create_index(
        op.f("ix_runtime_capability_sync_log_received_at"),
        "runtime_capability_sync_log",
        ["received_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_runtime_capability_sync_log_received_at"),
        table_name="runtime_capability_sync_log",
    )
    op.drop_index(
        op.f("ix_runtime_capability_sync_log_digest"),
        table_name="runtime_capability_sync_log",
    )
    op.drop_table("runtime_capability_sync_log")
    op.drop_index(
        "ix_runtime_capability_catalog_latest",
        table_name="runtime_capability_catalog",
    )
    op.drop_table("runtime_capability_catalog")

