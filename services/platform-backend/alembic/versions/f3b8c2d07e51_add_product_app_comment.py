"""add product_app_comment

What the team said about one record — ours, not the customer's store. A lead
lives in their Google Sheet; a note about it does not belong there. Keyed by
(section, opaque record key); the author may delete their own.

Revision ID: f3b8c2d07e51
Revises: d2e7f1a9c4b6
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3b8c2d07e51"
down_revision: str | Sequence[str] | None = "d2e7f1a9c4b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_app_comment",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("section_id", sa.String(length=80), nullable=False),
        sa.Column("record_key", sa.String(length=200), nullable=False),
        sa.Column("body", sa.String(length=2000), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(
            ["section_id"],
            ["product_app_section.id"],
            name=op.f("fk_product_app_comment_section_id_product_app_section"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_app_comment")),
    )
    op.create_index(
        "ix_product_app_comment_record",
        "product_app_comment",
        ["section_id", "record_key", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_product_app_comment_record", table_name="product_app_comment")
    op.drop_table("product_app_comment")
