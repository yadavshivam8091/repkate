"""add user_interaction table

UserInteraction stores durable per-account HITL events (compose_workflow,
missing_requirements, guided_login, approval, runtime_user_input).  The model
was defined without a corresponding Alembic migration; this migration
creates it retroactively.

Revision ID: f2a9d3e7b1c5
Revises: b3c9f1a47e62
Create Date: 2026-06-27 20:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'f2a9d3e7b1c5'
down_revision: str | None = 'b3c9f1a47e62'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'user_interaction',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('account_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=32), nullable=True),
        sa.Column(
            'interaction_type',
            sa.String(length=50),
            nullable=False,
        ),
        sa.Column(
            'source_ref',
            sa.String(length=160),
            nullable=False,
        ),
        sa.Column(
            'status',
            sa.String(length=20),
            nullable=False,
            server_default='pending',
        ),
        sa.Column('prompt_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('response_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(
            ['account_id'], ['account.id'],
            name=op.f('fk_user_interaction_account_id_account'),
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['user_id'], ['user.id'],
            name=op.f('fk_user_interaction_user_id_user'),
            ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_user_interaction')),
    )
    op.create_index(op.f('ix_user_interaction_account_id'), 'user_interaction', ['account_id'], unique=False)
    op.create_index(op.f('ix_user_interaction_user_id'), 'user_interaction', ['user_id'], unique=False)
    op.create_index(
        'ix_user_interaction_account_status_created',
        'user_interaction',
        ['account_id', 'status', 'created_at'],
        unique=False,
    )
    op.create_index(op.f('ix_user_interaction_interaction_type'), 'user_interaction', ['interaction_type'], unique=False)
    op.create_index(op.f('ix_user_interaction_source_ref'), 'user_interaction', ['source_ref'], unique=False)
    op.create_index(op.f('ix_user_interaction_status'), 'user_interaction', ['status'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_user_interaction_status'), table_name='user_interaction')
    op.drop_index(op.f('ix_user_interaction_source_ref'), table_name='user_interaction')
    op.drop_index(op.f('ix_user_interaction_interaction_type'), table_name='user_interaction')
    op.drop_index('ix_user_interaction_account_status_created', table_name='user_interaction')
    op.drop_index(op.f('ix_user_interaction_user_id'), table_name='user_interaction')
    op.drop_index(op.f('ix_user_interaction_account_id'), table_name='user_interaction')
    op.drop_table('user_interaction')
