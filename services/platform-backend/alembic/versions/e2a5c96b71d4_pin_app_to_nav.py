"""pin an app to the team's sidebar

An app that is live still takes three clicks to reach: Apps, the app, Open. A
pin puts it in the nav where the people who use it every day expect it.

Per ACCOUNT, not per user. An app is a team surface — the point of "Stock Desk"
is that the warehouse team opens it — so a pin that only the person who built it
could see would be the opposite of shipping it to them. Personal pinning is a
refinement on top of this, not a replacement for it.

Revision ID: e2a5c96b71d4
Revises: d7f2b41c88a6
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2a5c96b71d4"
down_revision: str | Sequence[str] | None = "d7f2b41c88a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_app",
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default="false"),
    )
    # The sidebar reads this on every page: one partial index rather than a scan
    # of every app the account owns.
    op.create_index(
        "ix_product_app_pinned",
        "product_app",
        ["account_id"],
        postgresql_where=sa.text("pinned"),
    )


def downgrade() -> None:
    op.drop_index("ix_product_app_pinned", table_name="product_app")
    op.drop_column("product_app", "pinned")
