"""draft apps, and a version history for what an app is made of

Two changes that go together.

`status` gains `draft`: an app now exists from the moment someone starts
building it, so the work survives a closed tab, a different device, and the
OAuth round trip that connecting an account requires. The column is a plain
varchar with no check constraint, so the value needs no DDL — this migration
exists to record the change and to carry the new table.

`product_app_version` is what `product_app.version` always promised and never
delivered: the column has existed since the beginning with a docstring about
rolling back a bad regeneration, and nothing ever wrote it.

A version is a MANIFEST, not a copy of the world: for each part it records the
name, the position, the spec and lens as they were, and a pin to the workflow
version behind it. Spec and transform are embedded rather than referenced
because neither has a history of its own — a section's spec is overwritten in
place and its transformer row is upserted, so a pointer would name a row whose
contents had since changed. `workflow_version_id` IS a safe pointer, because
workflow versions are append-only.

Revision ID: c4e91a37d5b2
Revises: b3c81f5d92a4
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4e91a37d5b2"
down_revision: str | Sequence[str] | None = "b3c81f5d92a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_app_version",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("app_id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        # Why this version exists, in the vocabulary of the thing that changed:
        # sections_changed · section_redesigned · workflow_promoted · activated.
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        # Stamped by the audit listener, like every other audited row.
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["app_id"], ["product_app.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("app_id", "version", name="uq_product_app_version_app_version"),
    )
    op.create_index(
        "ix_product_app_version_app", "product_app_version", ["app_id", "version"]
    )
    # Listing an account's apps now has to tell drafts from live ones on every
    # page load; without this it is a scan of every app the account owns.
    op.create_index(
        "ix_product_app_account_status", "product_app", ["account_id", "status"]
    )


def downgrade() -> None:
    op.drop_index("ix_product_app_account_status", table_name="product_app")
    op.drop_index("ix_product_app_version_app", table_name="product_app_version")
    op.drop_table("product_app_version")
