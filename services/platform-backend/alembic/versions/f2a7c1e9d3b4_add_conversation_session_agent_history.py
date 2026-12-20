"""add conversation_session.agent_history_json

Revision ID: f2a7c1e9d3b4
Revises: e9b6c2d4a8f1
Create Date: 2026-06-28 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2a7c1e9d3b4"
down_revision: str | Sequence[str] | None = "e9b6c2d4a8f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversation_session",
        sa.Column(
            "agent_history_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("conversation_session", "agent_history_json")
