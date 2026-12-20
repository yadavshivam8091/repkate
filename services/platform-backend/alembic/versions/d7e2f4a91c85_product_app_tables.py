"""product app tables: rename from workflow_app, add specs, transformer and data

Replaces the three `workflow_app*` tables with the `product_app*` family. The
rename is a drop-and-create rather than an ALTER because the feature is
unreleased and the previous tables held only dev scaffolding — nothing to
preserve, and a clean shape beats a chain of alters in the history.

What is new beyond the rename:
* `product_app.version` / `.domain` / `.spec` — composition version, custom
  host, app-level presentation spec.
* `product_app_section.spec` — per-section rendering spec, so republishing one
  workflow regenerates only its own section.
* `product_app_transformer` — the two-way map, pinned to (section, workflow
  version): the only place workflow coupling lives.
* `product_app_data` — rows materialised at write time so they outlive run
  retention (runs purge at 50).

Revision ID: d7e2f4a91c85
Revises: c3f5a91b7d40
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d7e2f4a91c85"
down_revision: str | Sequence[str] | None = "c3f5a91b7d40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_AUDIT = (
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("created_by", sa.String(length=80), nullable=True),
    sa.Column("updated_by", sa.String(length=80), nullable=True),
)


def upgrade() -> None:
    # Old shape — dev scaffolding only.
    op.drop_table("workflow_app_source")
    op.drop_table("workflow_app_section")
    op.drop_table("workflow_app")

    op.create_table(
        "product_app",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("icon", sa.String(length=60), nullable=True),
        sa.Column("accent", sa.String(length=40), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("spec", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("domain", sa.String(length=255), nullable=True),
        *_AUDIT,
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "slug", name="uq_product_app_account_slug"),
    )
    op.create_index("ix_product_app_account", "product_app", ["account_id"], unique=False)

    op.create_table(
        "product_app_section",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("app_id", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("icon", sa.String(length=60), nullable=True),
        sa.Column("archetype", sa.String(length=20), server_default="utility", nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("spec", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        *_AUDIT,
        sa.ForeignKeyConstraint(["app_id"], ["product_app.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_product_app_section_app", "product_app_section", ["app_id", "position"], unique=False
    )

    op.create_table(
        "product_app_source",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("section_id", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=20), server_default="workflow", nullable=False),
        sa.Column("workflow_id", sa.String(length=80), nullable=True),
        sa.Column("agent_ref", sa.String(length=80), nullable=True),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        *_AUDIT,
        sa.ForeignKeyConstraint(
            ["section_id"], ["product_app_section.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflow.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "section_id", "workflow_id", name="uq_product_app_source_section_wf"
        ),
    )
    op.create_index(
        "ix_product_app_source_workflow", "product_app_source", ["workflow_id"], unique=False
    )

    op.create_table(
        "product_app_transformer",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("section_id", sa.String(length=80), nullable=False),
        sa.Column("workflow_id", sa.String(length=80), nullable=False),
        sa.Column("workflow_version_id", sa.String(length=80), nullable=False),
        sa.Column("transform", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("source", sa.String(length=20), server_default="derived", nullable=False),
        sa.Column("spec_version", sa.String(length=20), server_default="1", nullable=False),
        *_AUDIT,
        sa.ForeignKeyConstraint(
            ["section_id"], ["product_app_section.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "section_id",
            "workflow_version_id",
            name="uq_product_app_transformer_section_version",
        ),
    )
    op.create_index(
        "ix_product_app_transformer_version",
        "product_app_transformer",
        ["workflow_version_id"],
        unique=False,
    )

    op.create_table(
        "product_app_data",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("section_id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("subject_key", sa.String(length=400), nullable=False),
        sa.Column("doc", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("state", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("last_run_id", sa.String(length=80), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        *_AUDIT,
        sa.ForeignKeyConstraint(
            ["section_id"], ["product_app_section.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "section_id", "subject_key", name="uq_product_app_data_section_subject"
        ),
    )
    op.create_index("ix_product_app_data_account_id", "product_app_data", ["account_id"])
    op.create_index(
        "ix_product_app_data_section_updated",
        "product_app_data",
        ["section_id", "updated_at"],
        unique=False,
    )
    op.create_index(
        "ix_product_app_data_state", "product_app_data", ["section_id", "state"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_product_app_data_state", table_name="product_app_data")
    op.drop_index("ix_product_app_data_section_updated", table_name="product_app_data")
    op.drop_index("ix_product_app_data_account_id", table_name="product_app_data")
    op.drop_table("product_app_data")
    op.drop_index("ix_product_app_transformer_version", table_name="product_app_transformer")
    op.drop_table("product_app_transformer")
    op.drop_index("ix_product_app_source_workflow", table_name="product_app_source")
    op.drop_table("product_app_source")
    op.drop_index("ix_product_app_section_app", table_name="product_app_section")
    op.drop_table("product_app_section")
    op.drop_index("ix_product_app_account", table_name="product_app")
    op.drop_table("product_app")

    op.create_table(
        "workflow_app",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("icon", sa.String(length=60), nullable=True),
        sa.Column("accent", sa.String(length=40), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("app_spec", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        *_AUDIT,
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "slug", name="uq_workflow_app_account_slug"),
    )
    op.create_table(
        "workflow_app_section",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("app_id", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("icon", sa.String(length=60), nullable=True),
        sa.Column("archetype", sa.String(length=20), server_default="utility", nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        *_AUDIT,
        sa.ForeignKeyConstraint(["app_id"], ["workflow_app.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "workflow_app_source",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("section_id", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=20), server_default="workflow", nullable=False),
        sa.Column("workflow_id", sa.String(length=80), nullable=True),
        sa.Column("agent_ref", sa.String(length=80), nullable=True),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        *_AUDIT,
        sa.ForeignKeyConstraint(
            ["section_id"], ["workflow_app_section.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflow.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "section_id", "workflow_id", name="uq_workflow_app_source_section_wf"
        ),
    )
