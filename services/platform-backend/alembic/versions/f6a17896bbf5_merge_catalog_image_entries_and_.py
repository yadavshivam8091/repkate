"""merge catalog image entries and connection lifecycle branches

Revision ID: f6a17896bbf5
Revises: 8c1d4e7f2a09, a1c7e4b8d902
Create Date: 2026-07-10 13:48:27.108068
"""
from __future__ import annotations

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = 'f6a17896bbf5'
down_revision: str | None = ('8c1d4e7f2a09', 'a1c7e4b8d902')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
