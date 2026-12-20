"""add orchestration job idempotency key

Revision ID: f7c3a9d1e602
Revises: d8f4a2c7e901
Create Date: 2026-07-13 04:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f7c3a9d1e602"
down_revision: str | Sequence[str] | None = "d8f4a2c7e901"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workflow_orchestration_job",
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
    )
    op.create_index(
        "uq_workflow_orchestration_idempotency_key",
        "workflow_orchestration_job",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_workflow_orchestration_idempotency_key",
        table_name="workflow_orchestration_job",
    )
    op.drop_column("workflow_orchestration_job", "idempotency_key")
