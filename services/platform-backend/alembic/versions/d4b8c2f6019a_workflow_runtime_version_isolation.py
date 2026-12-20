"""workflow_runtime: version-isolated runtimes (one per workflow_version)

Adds ``workflow_version_id`` so each deployed version gets its own runtime row,
swaps the ``(workflow_id, backend)`` uniqueness for ``(workflow_id,
workflow_version_id, backend)``, and indexes the new column.

Revision ID: d4b8c2f6019a
Revises: c7e2f9a14b65
Create Date: 2026-06-26 13:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd4b8c2f6019a'
down_revision: str | None = 'c7e2f9a14b65'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'workflow_runtime',
        sa.Column('workflow_version_id', sa.String(length=80), nullable=True),
    )
    op.create_index(
        'ix_workflow_runtime_workflow_version_id',
        'workflow_runtime',
        ['workflow_version_id'],
        unique=False,
    )
    # Version isolation: uniqueness now keyed by the version too.
    op.drop_constraint(
        'uq_workflow_runtime_workflow_id', 'workflow_runtime', type_='unique'
    )
    op.create_unique_constraint(
        'uq_workflow_runtime_version',
        'workflow_runtime',
        ['workflow_id', 'workflow_version_id', 'backend'],
    )
    # NOTE: `casbin_rule` is adapter-managed (not Alembic) — intentionally not dropped.


def downgrade() -> None:
    op.drop_constraint(
        'uq_workflow_runtime_version', 'workflow_runtime', type_='unique'
    )
    op.create_unique_constraint(
        'uq_workflow_runtime_workflow_id',
        'workflow_runtime',
        ['workflow_id', 'backend'],
    )
    op.drop_index(
        'ix_workflow_runtime_workflow_version_id', table_name='workflow_runtime'
    )
    op.drop_column('workflow_runtime', 'workflow_version_id')
