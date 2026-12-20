"""store image-specific runtime catalog entries for deploy-check

Revision ID: 8c1d4e7f2a09
Revises: f6a8c2d4e901
Create Date: 2026-07-09 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8c1d4e7f2a09"
down_revision: str | Sequence[str] | None = "f6a8c2d4e901"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runtime_capability_sync_log",
        sa.Column(
            "entries_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("runtime_capability_sync_log", "entries_json")
