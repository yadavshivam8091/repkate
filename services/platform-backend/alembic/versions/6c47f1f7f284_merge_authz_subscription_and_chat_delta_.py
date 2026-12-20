"""merge authz subscription and chat delta heads

Revision ID: 6c47f1f7f284
Revises: c4f1d2a9b8e7, e2b7d9c4a601
Create Date: 2026-06-28 01:14:16.722090
"""
from __future__ import annotations

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "6c47f1f7f284"
down_revision: str | Sequence[str] | None = ("c4f1d2a9b8e7", "e2b7d9c4a601")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
