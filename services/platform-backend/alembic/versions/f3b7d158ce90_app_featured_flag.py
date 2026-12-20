"""mark an app as featured in the marketplace

A platform decision, not the publisher's: anyone could tick "featured" on their
own app, and then it would mean nothing. Nothing in the product sets this yet —
it is set by whoever curates the marketplace — so it reads as false until
someone deliberately promotes an app.

Revision ID: f3b7d158ce90
Revises: e2a5c96b71d4
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3b7d158ce90"
down_revision: str | Sequence[str] | None = "e2a5c96b71d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_app",
        sa.Column("featured", sa.Boolean(), nullable=False, server_default="false"),
    )
    # No index on `installed_from` here: one already exists. The gallery's new
    # "how many teams use this" aggregate reads through it.


def downgrade() -> None:
    op.drop_column("product_app", "featured")
