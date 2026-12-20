"""Final run/event schema: activity events + scoreboard + run_result rename

The 7-table design (docs/architecture/WORKFLOW_CHAT_STREAM_PLAN.md, retention
section): NO partitions anywhere — runs are the retention unit (keep last N per
workflow, delete run-scoped rows by run_id), authoring activity dies with its
superseded version.

- workflow_activity_event  — authoring/edit log (draft + active versions only)
- run_activity_event       — one run's play-by-play (catch-up + history)
- workflow_run_step        — per-run execution scoreboard (current-state truth)
- workflow_run_metadata    → RENAMED workflow_run_result (+ timeline_json dropped:
  activity is event-wise rows, never a JSON blob)
- workflow_run             — + duration_ms, error_summary, latest_event_sequence

Revision ID: b8e3d1c7f4a2
Revises: a9c3f1e8d2b7
Create Date: 2026-07-02 18:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b8e3d1c7f4a2'
down_revision: str | None = 'a9c3f1e8d2b7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text('now()')


def _mixin_columns() -> list[sa.Column]:
    """id + timestamp/audit columns shared by the new tables (IdMixin/TimestampMixin)."""
    return [
        sa.Column('id', sa.String(length=80), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.Column('created_by', sa.String(length=80), nullable=True),
        sa.Column('updated_by', sa.String(length=80), nullable=True),
    ]


def upgrade() -> None:
    # -- authoring/edit log (kept only for draft + active versions) -----------
    op.create_table(
        'workflow_activity_event',
        sa.Column('account_id', sa.String(length=80), nullable=False),
        sa.Column('workflow_id', sa.String(length=80), nullable=False),
        sa.Column('workflow_version_id', sa.String(length=80), nullable=True),
        sa.Column('event_type', sa.String(length=100), nullable=False),
        sa.Column('sequence', sa.BigInteger(), nullable=False),
        sa.Column('actor_user_id', sa.String(length=80), nullable=True),
        sa.Column('origin_session_id', sa.String(length=80), nullable=True),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('payload_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        *_mixin_columns(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_workflow_activity_event')),
    )
    op.create_index(
        'ix_workflow_activity_event_workflow_seq',
        'workflow_activity_event',
        ['workflow_id', 'sequence'],
        unique=False,
    )
    op.create_index(
        'ix_workflow_activity_event_version',
        'workflow_activity_event',
        ['workflow_version_id'],
        unique=False,
    )

    # -- run activity log (event-wise rows; die with their run) ---------------
    op.create_table(
        'run_activity_event',
        sa.Column('account_id', sa.String(length=80), nullable=False),
        sa.Column('workflow_id', sa.String(length=80), nullable=False),
        sa.Column('workflow_version_id', sa.String(length=80), nullable=True),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('step_id', sa.String(length=200), nullable=True),
        sa.Column('event_type', sa.String(length=100), nullable=False),
        sa.Column('sequence', sa.BigInteger(), nullable=False),
        sa.Column('actor_user_id', sa.String(length=80), nullable=True),
        sa.Column('origin_session_id', sa.String(length=80), nullable=True),
        sa.Column('origin_tool_call_id', sa.String(length=80), nullable=True),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('payload_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        *_mixin_columns(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_run_activity_event')),
    )
    op.create_index(
        'ix_run_activity_event_run_seq',
        'run_activity_event',
        ['run_id', 'sequence'],
        unique=False,
    )
    op.create_index(
        'ix_run_activity_event_workflow',
        'run_activity_event',
        ['workflow_id'],
        unique=False,
    )

    # -- per-run execution scoreboard (current-state truth) -------------------
    op.create_table(
        'workflow_run_step',
        sa.Column('account_id', sa.String(length=80), nullable=False),
        sa.Column('workflow_id', sa.String(length=80), nullable=False),
        sa.Column('workflow_version_id', sa.String(length=80), nullable=True),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('step_id', sa.String(length=200), nullable=False),
        sa.Column('step_key', sa.String(length=200), nullable=True),
        sa.Column('step_label', sa.String(length=300), nullable=True),
        sa.Column('step_type', sa.String(length=50), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('attempt_count', sa.Integer(), nullable=False),
        sa.Column('input_summary_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('output_summary_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('error_summary', sa.Text(), nullable=True),
        sa.Column('last_event_id', sa.String(length=80), nullable=True),
        *_mixin_columns(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_workflow_run_step')),
        sa.UniqueConstraint('run_id', 'step_id', name='uq_workflow_run_step_run_step'),
    )
    op.create_index(
        'ix_workflow_run_step_run', 'workflow_run_step', ['run_id'], unique=False
    )

    # -- workflow_run_metadata → workflow_run_result (same row, honest name) ---
    op.drop_column('workflow_run_metadata', 'timeline_json')
    op.rename_table('workflow_run_metadata', 'workflow_run_result')
    op.execute(
        'ALTER TABLE workflow_run_result RENAME CONSTRAINT '
        'pk_workflow_run_metadata TO pk_workflow_run_result'
    )
    op.execute(
        'ALTER TABLE workflow_run_result RENAME CONSTRAINT '
        'uq_workflow_run_metadata_run_id TO uq_workflow_run_result_run_id'
    )
    op.execute(
        'ALTER TABLE workflow_run_result RENAME CONSTRAINT '
        'fk_workflow_run_metadata_run_id_workflow_run '
        'TO fk_workflow_run_result_run_id_workflow_run'
    )

    # -- workflow_run: list-view fields + the FE resume cursor ----------------
    op.add_column('workflow_run', sa.Column('duration_ms', sa.Integer(), nullable=True))
    op.add_column('workflow_run', sa.Column('error_summary', sa.Text(), nullable=True))
    op.add_column(
        'workflow_run',
        sa.Column('latest_event_sequence', sa.BigInteger(), nullable=False, server_default='0'),
    )


def downgrade() -> None:
    op.drop_column('workflow_run', 'latest_event_sequence')
    op.drop_column('workflow_run', 'error_summary')
    op.drop_column('workflow_run', 'duration_ms')
    op.execute(
        'ALTER TABLE workflow_run_result RENAME CONSTRAINT '
        'fk_workflow_run_result_run_id_workflow_run '
        'TO fk_workflow_run_metadata_run_id_workflow_run'
    )
    op.execute(
        'ALTER TABLE workflow_run_result RENAME CONSTRAINT '
        'uq_workflow_run_result_run_id TO uq_workflow_run_metadata_run_id'
    )
    op.execute(
        'ALTER TABLE workflow_run_result RENAME CONSTRAINT '
        'pk_workflow_run_result TO pk_workflow_run_metadata'
    )
    op.rename_table('workflow_run_result', 'workflow_run_metadata')
    op.add_column(
        'workflow_run_metadata',
        sa.Column('timeline_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.drop_index('ix_workflow_run_step_run', table_name='workflow_run_step')
    op.drop_table('workflow_run_step')
    op.drop_index('ix_run_activity_event_workflow', table_name='run_activity_event')
    op.drop_index('ix_run_activity_event_run_seq', table_name='run_activity_event')
    op.drop_table('run_activity_event')
    op.drop_index('ix_workflow_activity_event_version', table_name='workflow_activity_event')
    op.drop_index('ix_workflow_activity_event_workflow_seq', table_name='workflow_activity_event')
    op.drop_table('workflow_activity_event')
