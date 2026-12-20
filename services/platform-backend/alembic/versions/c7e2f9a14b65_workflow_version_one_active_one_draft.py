"""workflow_version: enforce at most one live + one draft per workflow

Revision ID: c7e2f9a14b65
Revises: a3f9c1b7e6d2
Create Date: 2026-06-26 12:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c7e2f9a14b65'
down_revision: str | None = 'a3f9c1b7e6d2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Partial unique indexes: ≤1 'active' (live) and ≤1 'draft' version per workflow.
    # 'superseded' (previous) versions are unconstrained (0..N).
    op.create_index(
        'uq_workflow_version_one_active',
        'workflow_version',
        ['workflow_id'],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        'uq_workflow_version_one_draft',
        'workflow_version',
        ['workflow_id'],
        unique=True,
        postgresql_where=sa.text("status = 'draft'"),
    )
    # NOTE: `casbin_rule` is adapter-managed (not Alembic) — intentionally not dropped.


def downgrade() -> None:
    op.drop_index('uq_workflow_version_one_draft', table_name='workflow_version')
    op.drop_index('uq_workflow_version_one_active', table_name='workflow_version')
