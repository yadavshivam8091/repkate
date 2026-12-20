"""add category column to workflow_template

Category was a key inside ``metadata_json``. The gallery filters by it on every
page load, and a JSONB key lookup cannot use an index the way a column can — so
it becomes a real column with one.

Backfilled from ``metadata_json->>'category'`` where present, defaulting to
``operations`` so no row is left without a shelf.

Hand-trimmed: autogenerate also wanted to drop ``casbin_rule`` and rewrite every
``user_interaction`` column. That is pre-existing drift between the models and
the database, unrelated to this change, and folding it in here would hide a
schema rewrite inside a one-column migration.

Revision ID: ae6968972f4c
Revises: 1513c8c5989c
Create Date: 2026-08-06 13:24:02.914817
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ae6968972f4c"
down_revision: str | None = "1513c8c5989c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Matches the taxonomy the template directory and the gallery both use.
DEFAULT_CATEGORY = "operations"


def upgrade() -> None:
    op.add_column(
        "workflow_template",
        sa.Column(
            "category",
            sa.String(length=40),
            nullable=False,
            server_default=DEFAULT_CATEGORY,
        ),
    )
    # Carry over whatever category the row already declared in metadata_json.
    op.execute(
        """
        UPDATE workflow_template
           SET category = metadata_json->>'category'
         WHERE metadata_json ? 'category'
           AND coalesce(metadata_json->>'category', '') <> ''
        """
    )
    op.create_index("ix_workflow_template_category", "workflow_template", ["category"])


def downgrade() -> None:
    op.drop_index("ix_workflow_template_category", table_name="workflow_template")
    op.drop_column("workflow_template", "category")
