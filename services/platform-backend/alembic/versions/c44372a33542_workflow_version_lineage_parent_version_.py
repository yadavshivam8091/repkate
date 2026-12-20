"""workflow_version lineage (parent_version_id + content_sha256)

Revision ID: c44372a33542
Revises: 4e6a1df4a827
Create Date: 2026-06-25 17:47:16.274114
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c44372a33542'
down_revision: str | None = '4e6a1df4a827'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'workflow_version',
        sa.Column('parent_version_id', sa.String(length=80), nullable=True),
    )
    # server_default='' backfills existing rows; the app sets the real hash on write.
    op.add_column(
        'workflow_version',
        sa.Column('content_sha256', sa.String(length=64), nullable=False, server_default=''),
    )
    # NOTE: `casbin_rule` is adapter-managed (not Alembic) — intentionally not dropped.


def downgrade() -> None:
    op.drop_column('workflow_version', 'content_sha256')
    op.drop_column('workflow_version', 'parent_version_id')
