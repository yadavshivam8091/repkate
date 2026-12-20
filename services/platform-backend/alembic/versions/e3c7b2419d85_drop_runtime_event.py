"""drop runtime_event

It was a private audit log: written on every sandbox transition, read by nothing —
no endpoint, no query, no stream. The same transitions now go to
`workflow_activity_event` through the events service, which is sequenced,
replayable (`GET /workflows/{id}/events`) and streamed (`/workflows/{id}/stream`).

`runtime_id` and `status` survive inside that event's `payload_json`.

Revision ID: e3c7b2419d85
Revises: d1f5a83c9e40
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e3c7b2419d85"
down_revision: str | None = "d1f5a83c9e40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_runtime_event_runtime_id", table_name="runtime_event")
    op.drop_index("ix_runtime_event_created_at", table_name="runtime_event")
    op.drop_table("runtime_event")


def downgrade() -> None:
    """Recreates the schema, not the rows — the audit history is gone."""
    op.create_table(
        "runtime_event",
        sa.Column("runtime_id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=True),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runtime_event")),
    )
    op.create_index(
        "ix_runtime_event_created_at", "runtime_event", ["created_at"], unique=False
    )
    op.create_index(
        "ix_runtime_event_runtime_id", "runtime_event", ["runtime_id"], unique=False
    )
