"""merge workflow kind and credit billing heads

Two heads grew from the same commit (7d32ba5) — `credit_billing_tables` and the
`section_from_capability` line that `workflow_kind` extends — leaving
``alembic upgrade head`` ambiguous. This revision only joins them: both branches
were already applied, so there is nothing to do in either direction.

Revision ID: 8ab71fcc76ed
Revises: b6d2f9c41a37, c2d8e14f7b60
Create Date: 2026-08-29 17:22:01.692031
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "8ab71fcc76ed"
down_revision: tuple[str, str] = ("b6d2f9c41a37", "c2d8e14f7b60")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """A merge point has no schema change of its own."""


def downgrade() -> None:
    """Splitting the lineages again would only re-create the ambiguity."""
