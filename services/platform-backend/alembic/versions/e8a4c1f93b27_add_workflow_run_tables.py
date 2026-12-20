"""workflow_run + workflow_run_metadata (the Run layer)

Lean version-pinned run row + its 1:1 deep-metadata companion.

Revision ID: e8a4c1f93b27
Revises: d4b8c2f6019a
Create Date: 2026-06-27 10:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'e8a4c1f93b27'
down_revision: str | None = 'd4b8c2f6019a'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text('now()')


def upgrade() -> None:
    op.create_table(
        'workflow_run',
        sa.Column('account_id', sa.String(length=80), nullable=False),
        sa.Column('workflow_id', sa.String(length=80), nullable=False),
        sa.Column('workflow_version_id', sa.String(length=80), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('trigger_source', sa.String(length=20), nullable=False),
        sa.Column('triggered_by_user_id', sa.String(length=80), nullable=True),
        sa.Column('idempotency_key', sa.String(length=200), nullable=False),
        sa.Column('trace_id', sa.String(length=80), nullable=True),
        sa.Column('runtime_id', sa.String(length=80), nullable=True),
        sa.Column('session_id', sa.String(length=80), nullable=True),
        sa.Column('ref_id', sa.String(length=200), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.String(length=80), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_workflow_run')),
        sa.UniqueConstraint('idempotency_key', name='uq_workflow_run_idempotency_key'),
    )
    op.create_index(
        'ix_workflow_run_account_id', 'workflow_run', ['account_id'], unique=False
    )
    op.create_index(
        'ix_workflow_run_workflow_status',
        'workflow_run',
        ['workflow_id', 'status'],
        unique=False,
    )
    op.create_index(
        'ix_workflow_run_workflow_created',
        'workflow_run',
        ['workflow_id', 'created_at'],
        unique=False,
    )

    op.create_table(
        'workflow_run_metadata',
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('account_id', sa.String(length=80), nullable=False),
        sa.Column('input_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('outputs_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('summary_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('error_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('timeline_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('id', sa.String(length=80), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.ForeignKeyConstraint(
            ['run_id'],
            ['workflow_run.id'],
            name=op.f('fk_workflow_run_metadata_run_id_workflow_run'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_workflow_run_metadata')),
        sa.UniqueConstraint('run_id', name='uq_workflow_run_metadata_run_id'),
    )
    # NOTE: `casbin_rule` is adapter-managed (not Alembic) — intentionally not dropped.


def downgrade() -> None:
    op.drop_table('workflow_run_metadata')
    op.drop_index('ix_workflow_run_workflow_created', table_name='workflow_run')
    op.drop_index('ix_workflow_run_workflow_status', table_name='workflow_run')
    op.drop_index('ix_workflow_run_account_id', table_name='workflow_run')
    op.drop_table('workflow_run')
