"""add available flag to capability catalog

Revision ID: 18883cc252f3
Revises: e5b7d3f1a208
Create Date: 2026-07-17 18:55:03.449056
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '18883cc252f3'
down_revision: str | None = 'e5b7d3f1a208'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'capability',
        sa.Column('available', sa.Boolean(), server_default='true', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('capability', 'available')
