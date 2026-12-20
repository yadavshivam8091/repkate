"""merge the seven open heads

The migration history had branched into seven independent heads, so no new
revision could be added without picking one arbitrarily and leaving the rest
dangling. This is a pure merge point: it declares ordering and runs no DDL, so
it is safe on a database that has already applied any subset of those heads.

Revision ID: b1a7c05d9e30
Revises: the seven heads listed in ``down_revision`` below
Create Date: 2026-08-20 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "b1a7c05d9e30"
down_revision: str | Sequence[str] | None = (
    "83986368b83e",
    "8c1d4e7f2a09",
    "a1c7e4b8d902",
    "a9c3f1e8d2b7",
    "e5b7d3f1a208",
    "f2a7c1e9d3b4",
    "f3b7d158ce90",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No-op: a merge revision only joins the branches."""


def downgrade() -> None:
    """No-op."""
