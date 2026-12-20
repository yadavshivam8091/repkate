"""remember which document a transform was designed against

A republish that changed nothing should not pay for a model call to rewrite the
same spec. Nullable: rows written before this simply re-design once.

Revision ID: f3d7b6c40a92
Revises: e5c9a2f81b64
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3d7b6c40a92"
down_revision: str | Sequence[str] | None = "e5c9a2f81b64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_app_transformer",
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("product_app_transformer", "content_sha256")
