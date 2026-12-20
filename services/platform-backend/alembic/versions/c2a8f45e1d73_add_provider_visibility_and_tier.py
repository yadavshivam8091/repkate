"""add capability_providers.show_on_ui + featured_tier

The catalog holds 754 providers. Listing all of them makes the connector picker
a directory to scroll rather than a place to pick, so visibility becomes opt-in
(``show_on_ui``, default FALSE) and the ones we do show carry a display tier
(``featured_tier``: "f1" top, then "f2", "f3"; NULL last).

Existing rows keep the column defaults — nothing is visible until it is curated,
which is the intent: a fresh import should not silently publish 754 cards.

Revision ID: c2a8f45e1d73
Revises: b7e3d914c05a
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2a8f45e1d73"
down_revision: str | Sequence[str] | None = "b7e3d914c05a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "capability_providers",
        sa.Column("show_on_ui", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "capability_providers",
        sa.Column("featured_tier", sa.String(8), nullable=True),
    )
    # The picker's only query shape: visible rows, ordered by tier.
    op.create_index(
        "ix_capability_providers_visible",
        "capability_providers",
        ["show_on_ui", "featured_tier"],
    )


def downgrade() -> None:
    op.drop_index("ix_capability_providers_visible", table_name="capability_providers")
    op.drop_column("capability_providers", "featured_tier")
    op.drop_column("capability_providers", "show_on_ui")
