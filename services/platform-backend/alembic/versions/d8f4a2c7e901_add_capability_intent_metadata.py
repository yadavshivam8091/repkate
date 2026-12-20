"""add capability intent and split immutable contract metadata

Revision ID: d8f4a2c7e901
Revises: c4e2a7d9b105
Create Date: 2026-07-13 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d8f4a2c7e901"
down_revision: str | Sequence[str] | None = "c4e2a7d9b105"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runtime_capability_catalog",
        sa.Column("intent", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    # Existing rows adopt the immutable execution fingerprint on their first
    # post-migration sync. New rows always populate it immediately.
    op.add_column(
        "runtime_capability_catalog",
        sa.Column("contract_json", sa.Text(), nullable=True),
    )
    # Old canonical rows do not satisfy the new required intent contract. Keep
    # their history, but remove them from the live projection until the current
    # runtime image re-syncs and adopts the new metadata/fingerprint.
    op.execute(
        sa.text(
            "UPDATE runtime_capability_catalog "
            "SET present_in_latest_image = false"
        )
    )


def downgrade() -> None:
    op.drop_column("runtime_capability_catalog", "contract_json")
    op.drop_column("runtime_capability_catalog", "intent")
