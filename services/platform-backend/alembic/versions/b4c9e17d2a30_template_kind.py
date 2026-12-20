"""carry the workflow kind on a template

A template's `workflow_json` already declares what it is — `workflow.v1` or
`agent_workflow.v1` — so the kind is derived from the document at every write,
never authored. It is a column rather than a `metadata_json` key for the same
reason `category` is one: it is a primary filter.

Every existing row is an ordinary workflow, so the server default is the whole
backfill.

Revision ID: b4c9e17d2a30
Revises: 8ab71fcc76ed
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4c9e17d2a30"
down_revision: str | Sequence[str] | None = "8ab71fcc76ed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workflow_template",
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="workflow"),
    )


def downgrade() -> None:
    op.drop_column("workflow_template", "kind")
