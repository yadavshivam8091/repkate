"""run projection: a row is a run, transformed at read time

Replaces write-time materialisation (`product_app_data`, one folded row per
subject, upserted at run finalize) with the app's own copy of run FACTS, read
through the section's one lens. See RUN_PROJECTION.md (LOCKED 2026-08-15).

Three moves:

* NEW `product_app_run` — one row per run, facts only, no FK into any run
  table so the engine's 50-run retention can never reach it.
* `product_app_source` gains the design-time pin (`workflow_version_id` +
  `content_sha256`, both moved from the transformer, because they describe the
  FEED) and loses `position` (ordering is a section concern; sources merge
  through one lens and runs sort by time).
* `product_app_transformer` becomes ONE per section: the per-version history
  is collapsed to the newest row per section, and its workflow columns drop.

`product_app_data` is dropped outright rather than kept "just in case" — every
value in it is recomputable from run facts, and keeping a stale second source
of truth is how the fold bug survived this long.

Revision ID: b3c81f5d92a4
Revises: a7f4c2e9b153
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b3c81f5d92a4"
down_revision: str | Sequence[str] | None = "a7f4c2e9b153"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ── The app's own run facts ──────────────────────────────────────────────
    op.create_table(
        "product_app_run",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("account_id", sa.String(length=40), nullable=False),
        sa.Column("workflow_id", sa.String(length=40), nullable=False),
        sa.Column("workflow_version_id", sa.String(length=40), nullable=False),
        # Soft ref to the engine's run — deliberately NO foreign key, so run
        # retention cannot cascade a delete into the app's history.
        sa.Column("run_id", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("last_completed_step_id", sa.String(length=200), nullable=True),
        sa.Column(
            "inputs", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            "outputs", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            "step_status",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.String(length=40), nullable=True),
        sa.Column("updated_by", sa.String(length=40), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", name="uq_product_app_run_run"),
    )
    # The section page: this workflow's runs, newest first.
    op.create_index(
        "ix_product_app_run_workflow_started",
        "product_app_run",
        ["workflow_id", "started_at"],
    )
    # Tiles: counts by status without a scan.
    op.create_index(
        "ix_product_app_run_workflow_status", "product_app_run", ["workflow_id", "status"]
    )
    op.create_index("ix_product_app_run_account", "product_app_run", ["account_id"])

    # ── The pin moves to the feed ───────────────────────────────────────────
    op.add_column(
        "product_app_source",
        sa.Column("workflow_version_id", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "product_app_source", sa.Column("content_sha256", sa.String(length=64), nullable=True)
    )
    # Carry across whatever the transformer already knew, so a section that is
    # already designed keeps its pin instead of looking never-designed.
    op.execute(
        """
        UPDATE product_app_source AS s
           SET workflow_version_id = t.workflow_version_id,
               content_sha256      = t.content_sha256
          FROM (
                SELECT DISTINCT ON (section_id)
                       section_id, workflow_id, workflow_version_id, content_sha256
                  FROM product_app_transformer
                 ORDER BY section_id, created_at DESC
               ) AS t
         WHERE s.section_id = t.section_id
           AND s.workflow_id = t.workflow_id
        """
    )
    op.drop_column("product_app_source", "position")

    # ── One lens per section ────────────────────────────────────────────────
    # Collapse BEFORE the unique constraint: a section with several pinned
    # versions keeps only its newest, which is the lens the read path would
    # have used anyway.
    op.execute(
        """
        DELETE FROM product_app_transformer AS t
         WHERE t.id NOT IN (
               SELECT DISTINCT ON (section_id) id
                 FROM product_app_transformer
                ORDER BY section_id, created_at DESC
              )
        """
    )
    op.drop_index("ix_product_app_transformer_version", table_name="product_app_transformer")
    op.drop_constraint(
        "uq_product_app_transformer_section_version",
        "product_app_transformer",
        type_="unique",
    )
    op.drop_column("product_app_transformer", "workflow_id")
    op.drop_column("product_app_transformer", "workflow_version_id")
    op.drop_column("product_app_transformer", "content_sha256")
    op.create_unique_constraint(
        "uq_product_app_transformer_section", "product_app_transformer", ["section_id"]
    )

    # ── The folded store goes ───────────────────────────────────────────────
    op.drop_table("product_app_data")


def downgrade() -> None:
    """Restores the SHAPE, not the folded rows.

    `product_app_data` came back empty by definition: its contents were a
    projection of runs, and the projection now lives at read time. Re-running
    the old materialiser over retained runs is the only way to refill it, which
    is exactly the fragility this migration removes.
    """
    op.create_table(
        "product_app_data",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("section_id", sa.String(length=40), nullable=False),
        sa.Column("account_id", sa.String(length=40), nullable=False),
        sa.Column("subject_key", sa.String(length=400), nullable=False),
        sa.Column(
            "doc", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("last_run_id", sa.String(length=40), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.String(length=40), nullable=True),
        sa.Column("updated_by", sa.String(length=40), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["section_id"], ["product_app_section.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint(
            "section_id", "subject_key", name="uq_product_app_data_section_subject"
        ),
    )
    op.create_index(
        "ix_product_app_data_section_updated", "product_app_data", ["section_id", "updated_at"]
    )
    op.create_index("ix_product_app_data_state", "product_app_data", ["section_id", "state"])
    op.create_index("ix_product_app_data_account_id", "product_app_data", ["account_id"])

    op.drop_constraint(
        "uq_product_app_transformer_section", "product_app_transformer", type_="unique"
    )
    op.add_column(
        "product_app_transformer",
        sa.Column("workflow_id", sa.String(length=40), nullable=False, server_default=""),
    )
    op.add_column(
        "product_app_transformer",
        sa.Column(
            "workflow_version_id", sa.String(length=40), nullable=False, server_default=""
        ),
    )
    op.add_column(
        "product_app_transformer", sa.Column("content_sha256", sa.String(length=64), nullable=True)
    )
    # Put back what the source has been carrying in the meantime.
    op.execute(
        """
        UPDATE product_app_transformer AS t
           SET workflow_id         = COALESCE(s.workflow_id, ''),
               workflow_version_id = COALESCE(s.workflow_version_id, ''),
               content_sha256      = s.content_sha256
          FROM product_app_source AS s
         WHERE s.section_id = t.section_id
        """
    )
    op.create_unique_constraint(
        "uq_product_app_transformer_section_version",
        "product_app_transformer",
        ["section_id", "workflow_version_id"],
    )
    op.create_index(
        "ix_product_app_transformer_version", "product_app_transformer", ["workflow_version_id"]
    )

    op.add_column(
        "product_app_source",
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
    )
    op.drop_column("product_app_source", "content_sha256")
    op.drop_column("product_app_source", "workflow_version_id")

    op.drop_index("ix_product_app_run_account", table_name="product_app_run")
    op.drop_index("ix_product_app_run_workflow_status", table_name="product_app_run")
    op.drop_index("ix_product_app_run_workflow_started", table_name="product_app_run")
    op.drop_table("product_app_run")
