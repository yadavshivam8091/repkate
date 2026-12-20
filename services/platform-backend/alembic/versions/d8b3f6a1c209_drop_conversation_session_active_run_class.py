"""drop conversation_session.active_run_class (write-only, never read)

Revision ID: d8b3f6a1c209
Revises: a4f1e8c6d203
Create Date: 2026-07-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8b3f6a1c209"
down_revision: str | None = "a4f1e8c6d203"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("conversation_session", "active_run_class")


def downgrade() -> None:
    op.add_column(
        "conversation_session",
        sa.Column("active_run_class", sa.String(length=40), nullable=True),
    )
