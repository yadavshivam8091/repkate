"""one activity log for the whole product

Who did what, to what, and where — apps, workflows, connections, membership, and
run milestones, in one table that every surface reads with a single index scan.

It SUPERSEDES `account_audit_event`: same shape, one writer (user_service's
`record_audit_event`), zero rows. That method now writes here instead, so its
seven call sites are untouched and the old table goes.

It does NOT supersede `run_activity_event`. That one is a replayable per-step
stream read by the live run view — thousands of rows per run. A run contributes
two or three rows here (started, finished, an approval); its frames stay where
they are, or one busy schedule buries every human action in the account.

`workflow_activity_event` is left alone too: it carries the authoring SSE
stream's sequence numbers and per-version retention. It has never been written
to, and pointing it here would mean rebuilding that stream for no read anyone
has asked for yet.

Revision ID: d7f2b41c88a6
Revises: c4e91a37d5b2
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d7f2b41c88a6"
down_revision: str | Sequence[str] | None = "c4e91a37d5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "activity_event",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("actor_kind", sa.String(length=16), nullable=False, server_default="user"),
        sa.Column("actor_user_id", sa.String(length=64), nullable=True),
        sa.Column("actor_label", sa.String(length=80), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("subject_type", sa.String(length=24), nullable=False),
        sa.Column("subject_id", sa.String(length=64), nullable=False),
        sa.Column("subject_label", sa.String(length=200), nullable=True),
        sa.Column("app_id", sa.String(length=64), nullable=True),
        sa.Column("workflow_id", sa.String(length=64), nullable=True),
        sa.Column("run_id", sa.String(length=64), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        # No foreign keys, on purpose: an event about a deleted app is still a
        # true record of what happened, and cascading it away would erase the
        # only evidence that it ever existed.
    )
    op.create_index("ix_activity_event_account", "activity_event", ["account_id", "created_at"])
    op.create_index("ix_activity_event_app", "activity_event", ["app_id", "created_at"])
    op.create_index(
        "ix_activity_event_workflow", "activity_event", ["workflow_id", "created_at"]
    )
    op.create_index(
        "ix_activity_event_subject",
        "activity_event",
        ["subject_type", "subject_id", "created_at"],
    )

    op.drop_table("account_audit_event")


def downgrade() -> None:
    op.create_table(
        "account_audit_event",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("actor_user_id", sa.String(length=64), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=50), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
    )
    op.drop_index("ix_activity_event_subject", table_name="activity_event")
    op.drop_index("ix_activity_event_workflow", table_name="activity_event")
    op.drop_index("ix_activity_event_app", table_name="activity_event")
    op.drop_index("ix_activity_event_account", table_name="activity_event")
    op.drop_table("activity_event")
