"""add capability_providers.display_category + long_description

Two curation fields for the connector picker.

``display_category`` is a USER-FACING grouping ("payments", "crm", "messaging")
so the picker can be filtered. It is deliberately NOT the existing ``category``
column, which is structural — that one holds "connector" | "browser" and decides
the capability-ref prefix (``connector_ref:`` vs ``portal_ref:``) plus which rows
project into the picker at all. Overloading it would change capability refs.

``long_description`` is the detail-view copy. Backfilled from ``description`` so
nothing renders blank before the real text is written; NULL is reserved for
"never had any description at all".

Revision ID: e4c7b219af86
Revises: c2a8f45e1d73
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4c7b219af86"
down_revision: str | Sequence[str] | None = "c2a8f45e1d73"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "capability_providers",
        sa.Column("display_category", sa.String(60), nullable=True),
    )
    op.add_column(
        "capability_providers",
        sa.Column("long_description", sa.Text(), nullable=True),
    )
    # Seed the long copy from what we already have. Empty descriptions stay NULL
    # rather than becoming an empty string, so "unwritten" and "written as blank"
    # remain distinguishable.
    op.execute(
        """
        UPDATE capability_providers
           SET long_description = description
         WHERE description IS NOT NULL AND description <> ''
        """
    )
    # Filtering the picker by category is the only query this column serves.
    op.create_index(
        "ix_capability_providers_display_category",
        "capability_providers",
        ["display_category"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_capability_providers_display_category", table_name="capability_providers"
    )
    op.drop_column("capability_providers", "long_description")
    op.drop_column("capability_providers", "display_category")
