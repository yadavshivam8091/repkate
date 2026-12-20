"""remember which public app a copy came from

Provenance only, no FK: deleting the original must leave the copy working, and
still say where it came from. The gallery reads it to show "Installed".

Revision ID: e5c9a2f81b64
Revises: d4b8e1f27a35
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5c9a2f81b64"
down_revision: str | Sequence[str] | None = "d4b8e1f27a35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_app", sa.Column("installed_from", sa.String(length=80), nullable=True)
    )
    op.create_index(
        "ix_product_app_installed_from", "product_app", ["account_id", "installed_from"]
    )


def downgrade() -> None:
    op.drop_index("ix_product_app_installed_from", table_name="product_app")
    op.drop_column("product_app", "installed_from")
