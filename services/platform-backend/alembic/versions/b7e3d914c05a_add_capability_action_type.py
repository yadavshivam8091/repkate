"""add capability_providers_action.type (action | trigger)

A provider publishes both invokable actions and run-starting triggers. They share
this table because everything else about them is identical — same provider, same
connection, same input/output schemas, same executor shape — so the only thing
that needs to distinguish them is which one it is.

Existing rows are all actions (triggers were never imported), so the backfill is
the column default.

Revision ID: b7e3d914c05a
Revises: a4f1c72b9e30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e3d914c05a"
down_revision: str | Sequence[str] | None = "a4f1c72b9e30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "capability_providers_action",
        sa.Column("type", sa.String(20), nullable=False, server_default="action"),
    )
    op.create_index("ix_capability_providers_action_type", "capability_providers_action", ["type"])


def downgrade() -> None:
    op.drop_index("ix_capability_providers_action_type", table_name="capability_providers_action")
    op.drop_column("capability_providers_action", "type")
