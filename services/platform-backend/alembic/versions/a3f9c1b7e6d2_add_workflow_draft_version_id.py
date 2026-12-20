"""workflow.draft_version_id (draft coexists with the live active version)

Revision ID: a3f9c1b7e6d2
Revises: c44372a33542
Create Date: 2026-06-26 10:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a3f9c1b7e6d2'
down_revision: str | None = 'c44372a33542'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The in-progress DRAFT version, pointed at separately from ``active_version_id``
    # (the LIVE version) so a live workflow keeps running while a new draft is authored.
    op.add_column(
        'workflow',
        sa.Column('draft_version_id', sa.String(length=80), nullable=True),
    )
    # NOTE: `casbin_rule` is adapter-managed (not Alembic) — intentionally not dropped.


def downgrade() -> None:
    op.drop_column('workflow', 'draft_version_id')
