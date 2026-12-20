"""add capability capability_class

One flat class per catalog action — "email", "message", "table", "agent", … —
telling the UI which view to render (compose bubble, sheet, form). On the
ACTION row, not the provider, because the class genuinely varies within one
provider: gmail send_email is "email" while gmail search_mail is a plain read.
Null means "generic form", which is the correct default for the long tail;
the featured tier is seeded by hand and the rest backfilled offline later.

Revision ID: b1c4d7e2a903
Revises: ae6968972f4c
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b1c4d7e2a903"
down_revision: str | Sequence[str] | None = "ae6968972f4c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "capability_providers_action",
        sa.Column("capability_class", sa.String(length=40), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("capability_providers_action", "capability_class")
