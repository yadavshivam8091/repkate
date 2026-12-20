"""add icon_url to capability catalog

Revision ID: a4f1e8c6d203
Revises: 18883cc252f3
Create Date: 2026-07-17 19:20:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a4f1e8c6d203'
down_revision: str | None = '18883cc252f3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'capability',
        sa.Column('icon_url', sa.String(length=1000), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('capability', 'icon_url')
