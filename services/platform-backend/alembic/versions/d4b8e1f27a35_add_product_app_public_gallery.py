"""publish an app to the gallery

Two columns, no new table. A gallery bundle IS an app — the platform account's
public one — so the five product_app tables already describe it exactly, and a
user can publish their own app the same way. Installing copies; nothing is
shared afterwards.

Revision ID: d4b8e1f27a35
Revises: f1a6c8e34b27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4b8e1f27a35"
down_revision: str | Sequence[str] | None = "f1a6c8e34b27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_app",
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column("product_app", sa.Column("category", sa.String(length=40), nullable=True))
    # The gallery reads across accounts, so it must not scan every app.
    op.create_index(
        "ix_product_app_public",
        "product_app",
        ["is_public"],
        postgresql_where=sa.text("is_public"),
    )


def downgrade() -> None:
    op.drop_index("ix_product_app_public", table_name="product_app")
    op.drop_column("product_app", "category")
    op.drop_column("product_app", "is_public")
