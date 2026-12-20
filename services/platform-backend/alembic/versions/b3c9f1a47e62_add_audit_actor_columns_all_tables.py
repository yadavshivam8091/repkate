"""add created_by / updated_by audit-actor columns to all tables

Adds the "who" half of the audit trail (the "when" half — created_at/updated_at —
already exists). Values are a user id or a system sentinel ("system:scheduler"…),
so they are plain nullable strings, NOT foreign keys to user.id. Auto-stamped by
the before_flush listener in db.base from the ambient audit actor.

Revision ID: b3c9f1a47e62
Revises: a2f5e8c14d93
Create Date: 2026-06-27 19:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b3c9f1a47e62'
down_revision: str | None = 'a2f5e8c14d93'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Every table carrying the audit-trail mixins. account_notification_prefs is
# included (created in the immediately-preceding migration without these columns).
_TABLES: tuple[str, ...] = (
    "usage_ledger_entry",
    "billing_subscription",
    "billing_usage_limit",
    "capability",
    "confidence_record",
    "conversation_session",
    "conversation_message",
    "credential_ref",
    "workflow_credential_binding",
    "connect_session",
    "notification",
    "notification_delivery_attempt",
    "schedule",
    "scheduler_outbox",
    "account",
    "user",
    "membership",
    "user_profile",
    "account_invitation",
    "ownership_recovery",
    "account_audit_event",
    "platform_membership",
    "ops_account_access",
    "oauth_account",
    "refresh_token",
    "otp_code",
    "account_notification_prefs",
    "workflow_access",
    "workflow_orchestration_event",
    "workflow_orchestration_job",
    "recipe",
    "workflow",
    "workflow_template",
    "workflow_version",
    "workflow_run",
    "workflow_run_metadata",
    "runtime_event",
    "workflow_runtime",
)


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(table, sa.Column("created_by", sa.String(length=80), nullable=True))
        op.add_column(table, sa.Column("updated_by", sa.String(length=80), nullable=True))


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_column(table, "updated_by")
        op.drop_column(table, "created_by")
