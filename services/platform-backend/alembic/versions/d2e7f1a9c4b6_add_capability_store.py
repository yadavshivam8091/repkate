"""add capability store metadata

`store` tags a catalog action with the role it plays for a storage section
(list_rows / get_row / add_row / update_row) and how its inputs and outputs
map onto the generic store contract. Null means "not a store action".

Revision ID: d2e7f1a9c4b6
Revises: a1c4e93b7d20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d2e7f1a9c4b6"
down_revision: str | Sequence[str] | None = "a1c4e93b7d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "capability_providers_action",
        sa.Column("store", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("capability_providers_action", "store")
