"""add active conversation generation message id

Revision ID: c4e2a7d9b105
Revises: b3f1c9a2d704
Create Date: 2026-07-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4e2a7d9b105"
down_revision: str | None = "b3f1c9a2d704"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversation_session",
        sa.Column("active_gen_message_id", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "conversation_session",
        sa.Column("active_gen_started_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("conversation_session", "active_gen_started_at")
    op.drop_column("conversation_session", "active_gen_message_id")
