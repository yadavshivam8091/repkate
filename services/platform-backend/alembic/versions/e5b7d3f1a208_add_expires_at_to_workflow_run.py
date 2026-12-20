"""add expires_at to workflow_run

Revision ID: e5b7d3f1a208
Revises: a3e8f6c2d914
Create Date: 2026-07-16 21:30:00.000000

Queued-run TTL: a run may sit ``queued`` (never claimed by a container) while a
transient runtime outage recovers — a provision failure at dispatch no longer
fails the run. ``expires_at`` bounds that wait: the reconciler EXPIRES a run
still queued past this instant (→ failed, ``runtime_never_available``). Set at
trigger from ``run_queue_ttl_sec``; NULL once the run starts or when TTL is off.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b7d3f1a208"
down_revision: str | Sequence[str] | None = "a3e8f6c2d914"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workflow_run",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    # The reconciler scans queued, never-started runs for expiry. A partial index
    # keeps that sweep cheap even as terminal rows accumulate.
    op.create_index(
        "ix_workflow_run_queued_expiry",
        "workflow_run",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("status = 'queued' AND started_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_workflow_run_queued_expiry", table_name="workflow_run")
    op.drop_column("workflow_run", "expires_at")
