"""add capability execution definition

Revision ID: f9a2c6d7e410
Revises: e3c7b2419d85
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "f9a2c6d7e410"
down_revision: str | Sequence[str] | None = "e3c7b2419d85"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "capability_catalog",
        sa.Column("execution_definition", _JSON, nullable=True),
    )


def downgrade() -> None:
    op.drop_column("capability_catalog", "execution_definition")
