"""add workflow app container tables

Composition only: the app, its named sections, what backs each section, and
and nothing else. Access is account membership — apps add no second identity
system — and business/case data lands later in its own schema, so nothing here
is on a run's write path.

Revision ID: c3f5a91b7d40
Revises: b1c4d7e2a903
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3f5a91b7d40"
down_revision: str | Sequence[str] | None = "b1c4d7e2a903"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workflow_app",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("icon", sa.String(length=60), nullable=True),
        sa.Column("accent", sa.String(length=40), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column(
            "app_spec",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "slug", name="uq_workflow_app_account_slug"),
    )
    op.create_index("ix_workflow_app_account", "workflow_app", ["account_id"], unique=False)

    op.create_table(
        "workflow_app_section",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("app_id", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("icon", sa.String(length=60), nullable=True),
        sa.Column("archetype", sa.String(length=20), nullable=False, server_default="utility"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(["app_id"], ["workflow_app.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workflow_app_section_app", "workflow_app_section", ["app_id", "position"], unique=False
    )

    op.create_table(
        "workflow_app_source",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("section_id", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="workflow"),
        sa.Column("workflow_id", sa.String(length=80), nullable=True),
        sa.Column("agent_ref", sa.String(length=80), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(["section_id"], ["workflow_app_section.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflow.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("section_id", "workflow_id", name="uq_workflow_app_source_section_wf"),
    )
    op.create_index(
        "ix_workflow_app_source_workflow", "workflow_app_source", ["workflow_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_workflow_app_source_workflow", table_name="workflow_app_source")
    op.drop_table("workflow_app_source")
    op.drop_index("ix_workflow_app_section_app", table_name="workflow_app_section")
    op.drop_table("workflow_app_section")
    op.drop_index("ix_workflow_app_account", table_name="workflow_app")
    op.drop_table("workflow_app")
