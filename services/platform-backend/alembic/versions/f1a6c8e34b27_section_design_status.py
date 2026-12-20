"""track whether a section has been designed yet

An app is created immediately and its sections are designed by a worker, so a
section exists before its spec does. `design_status` is what the app view reads
to decide between "Designing…", the real section, and an honest error with a
retry — there is no generic fallback spec to fall back to.

Revision ID: f1a6c8e34b27
Revises: e8b3d5c72f19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1a6c8e34b27"
down_revision: str | Sequence[str] | None = "e8b3d5c72f19"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_app_section",
        sa.Column("design_status", sa.String(length=20), server_default="pending", nullable=False),
    )
    op.add_column(
        "product_app_section", sa.Column("design_error", sa.Text(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("product_app_section", "design_error")
    op.drop_column("product_app_section", "design_status")
