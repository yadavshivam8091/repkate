"""update razorpay cashfree connection type to basic_auth

Revision ID: a9c3f1e8d2b7
Revises: 7b3e8d0c4a91
Create Date: 2026-06-29 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9c3f1e8d2b7"
down_revision: str | Sequence[str] | None = "7b3e8d0c4a91"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BASIC_AUTH_PROVIDERS = [
    "connector_ref:razorpay",
    "connector_ref:cashfree",
]


def upgrade() -> None:
    capability = sa.table(
        "capability",
        sa.column("ref", sa.String),
        sa.column("connection_type", sa.String),
    )
    op.execute(
        capability.update()
        .where(capability.c.ref.in_(_BASIC_AUTH_PROVIDERS))
        .values(connection_type="basic_auth")
    )


def downgrade() -> None:
    capability = sa.table(
        "capability",
        sa.column("ref", sa.String),
        sa.column("connection_type", sa.String),
    )
    op.execute(
        capability.update()
        .where(capability.c.ref.in_(_BASIC_AUTH_PROVIDERS))
        .values(connection_type="credential")
    )
