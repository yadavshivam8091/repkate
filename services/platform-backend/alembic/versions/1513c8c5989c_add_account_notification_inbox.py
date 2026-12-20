"""add account_notification inbox

The in-app notification feed behind the bell. Separate from ``notification``,
which is a per-recipient delivery ledger with retries and provider references —
this one has read state and no delivery lifecycle.

Hand-trimmed from autogenerate, which also picked up unrelated pre-existing
drift between the models and the live database.

Revision ID: 1513c8c5989c
Revises: 7215b1f19091
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1513c8c5989c"
down_revision: str | Sequence[str] | None = "7215b1f19091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "account_notification",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=60), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("entity_type", sa.String(length=40), nullable=True),
        sa.Column("entity_id", sa.String(length=80), nullable=True),
        sa.Column("collapse_key", sa.String(length=200), nullable=True),
        sa.Column("occurrence_count", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "last_occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_notification")),
    )
    # The only read path: one account's feed, unread first, newest first.
    op.create_index(
        "ix_account_notification_feed",
        "account_notification",
        ["account_id", "read_at", "last_occurred_at"],
    )
    # Collapsing: one OPEN row per cause. Partial, so a read item never blocks
    # the next occurrence from creating a fresh row.
    op.create_index(
        "ix_account_notification_collapse",
        "account_notification",
        ["account_id", "collapse_key"],
        unique=True,
        postgresql_where=sa.text("read_at IS NULL AND collapse_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_account_notification_collapse",
        table_name="account_notification",
        postgresql_where=sa.text("read_at IS NULL AND collapse_key IS NOT NULL"),
    )
    op.drop_index("ix_account_notification_feed", table_name="account_notification")
    op.drop_table("account_notification")
