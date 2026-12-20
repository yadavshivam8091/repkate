"""recipe.v1 canonical body + digest columns

Revision ID: b3f1c9a2d704
Revises: e7b2c8d9a401
Create Date: 2026-07-10 18:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "b3f1c9a2d704"
down_revision: str | None = "e7b2c8d9a401"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # recipe.v1 authoritative body (the runtime executes this) + its digest (the
    # runtime pins + verifies it). Nullable so legacy rows survive the migration.
    op.add_column("recipe", sa.Column("body_json", JSONB(), nullable=True))
    op.add_column("recipe", sa.Column("sha256", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("recipe", "sha256")
    op.drop_column("recipe", "body_json")
