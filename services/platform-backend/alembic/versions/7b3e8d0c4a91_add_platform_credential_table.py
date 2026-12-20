"""add platform credential table

Revision ID: 7b3e8d0c4a91
Revises: 25de4c7f3001
Create Date: 2026-06-29 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7b3e8d0c4a91"
down_revision: str | None = "25de4c7f3001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "platform_credential",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("provider_ref", sa.String(length=200), nullable=False),
        sa.Column(
            "credential_type",
            sa.Enum(
                "api_key",
                "oauth2",
                "username_password",
                name="platform_credential_type_enum",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("encrypted_secret", sa.Text(), nullable=False),
        sa.Column("key_version", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False
        ),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_credential")),
    )
    op.create_index(
        op.f("ix_platform_credential_provider_ref"),
        "platform_credential",
        ["provider_ref"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_platform_credential_provider_ref"), table_name="platform_credential"
    )
    op.drop_table("platform_credential")
