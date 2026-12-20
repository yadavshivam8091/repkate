"""flag a section whose workflow changed under it

A republish that changed the document rebuilds the spec. The new screen may not
say what the person who set it up agreed to, so the section says so until
someone looks (FAILURE_MODES A1).

Revision ID: a7f4c2e9b153
Revises: f3d7b6c40a92
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7f4c2e9b153"
down_revision: str | Sequence[str] | None = "f3d7b6c40a92"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_app_section",
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("product_app_section", "needs_review")
