"""carry a frozen app spec on curated templates

A curated template already knows what its app should look like — it was
authored once, offline, and reviewed by a human. Installing it must therefore
be a COPY, never an LLM call: instant, free, and identical for every account
that installs it.

`app_spec_json` holds `{app, section, transformer}` for the template's single
section. Null means the template predates this and its app is authored on
install like any custom workflow.

Revision ID: e8b3d5c72f19
Revises: d7e2f4a91c85
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "e8b3d5c72f19"
down_revision: str | Sequence[str] | None = "d7e2f4a91c85"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("workflow_template", sa.Column("app_spec_json", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("workflow_template", "app_spec_json")
