"""add account_notification_prefs table

Revision ID: a2f5e8c14d93
Revises: e8a4c1f93b27
Create Date: 2026-06-27 18:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a2f5e8c14d93'
down_revision: str | None = 'e8a4c1f93b27'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text('now()')


def upgrade() -> None:
    op.create_table(
        'account_notification_prefs',
        sa.Column('account_id', sa.String(length=80), nullable=False),
        sa.Column('whatsapp_alerts', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('email_digest', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('run_failure_alerts', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('input_required_alerts', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=_NOW),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=_NOW),
        sa.ForeignKeyConstraint(['account_id'], ['account.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('account_id'),
    )
    # created_by / updated_by are added across all tables by the audit-columns migration.


def downgrade() -> None:
    op.drop_table('account_notification_prefs')
