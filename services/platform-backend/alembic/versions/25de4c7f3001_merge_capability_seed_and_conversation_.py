"""merge_capability_seed_and_conversation_branches

Revision ID: 25de4c7f3001
Revises: 83986368b83e, f2a7c1e9d3b4
Create Date: 2026-06-28 21:22:51.087110
"""
from __future__ import annotations

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = '25de4c7f3001'
down_revision: str | None = ('83986368b83e', 'f2a7c1e9d3b4')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
