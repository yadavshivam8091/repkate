"""a workflow is either a step-by-step workflow or an agent

Same table, same versions, same authoring turn — only the shape of the thing
being authored differs, so a discriminator is the whole change. `workflow` is
the ordinary step-based kind and the default, which is why every existing row
reads correctly without a backfill.

The conversation session carries it too: the classifier decides which kind a
conversation is authoring BEFORE any workflow row exists, and that decision has
to survive until the first save.

Revision ID: b6d2f9c41a37
Revises: a4e9c31b7d58
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b6d2f9c41a37"
down_revision: str | Sequence[str] | None = "a4e9c31b7d58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workflow",
        sa.Column("kind", sa.String(20), nullable=False, server_default="workflow"),
    )
    # No index: nothing lists by kind yet. The listing that eventually splits the
    # two can add one when it exists.
    op.add_column(
        "conversation_session",
        sa.Column("kind", sa.String(20), nullable=False, server_default="workflow"),
    )


def downgrade() -> None:
    op.drop_column("conversation_session", "kind")
    op.drop_column("workflow", "kind")
