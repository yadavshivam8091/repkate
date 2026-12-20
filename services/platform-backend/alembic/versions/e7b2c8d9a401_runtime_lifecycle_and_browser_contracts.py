"""runtime lifecycle rolls and browser executor persistence

Revision ID: e7b2c8d9a401
Revises: f6a17896bbf5
Create Date: 2026-07-10 16:30:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7b2c8d9a401"
down_revision: str | None = "f6a17896bbf5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("workflow_runtime", sa.Column("roll_pending_image", sa.String(length=200), nullable=True))

    # The table predates browser-executor recipes. A partial unique constraint gives
    # each (portal, action) exactly one current promoted recipe without losing history.
    op.create_index(
        "uq_recipe_one_promoted", "recipe", ["portal", "action"], unique=True,
        postgresql_where=sa.text("status = 'promoted'"),
    )

    op.add_column("user_interaction", sa.Column("interaction_key", sa.String(length=300), nullable=True))
    op.add_column("user_interaction", sa.Column("run_id", sa.String(length=80), nullable=True))
    op.add_column("user_interaction", sa.Column("op_id", sa.String(length=200), nullable=True))
    op.add_column("user_interaction", sa.Column("protocol", sa.String(length=40), nullable=True))
    op.add_column("user_interaction", sa.Column("context_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")))
    op.add_column("user_interaction", sa.Column("agui_interrupt_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")))
    op.add_column("user_interaction", sa.Column("required_refs_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")))
    op.add_column("user_interaction", sa.Column("output_bindings_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")))
    op.create_index("ix_user_interaction_run_id", "user_interaction", ["run_id"])
    op.create_index(
        "uq_user_interaction_interaction_key", "user_interaction", ["interaction_key"], unique=True,
        postgresql_where=sa.text("interaction_key IS NOT NULL"),
    )

    op.add_column("run_activity_event", sa.Column("event_key", sa.String(length=300), nullable=True))
    op.add_column("run_activity_event", sa.Column("portal", sa.String(length=120), nullable=True))
    op.add_column("run_activity_event", sa.Column("action", sa.String(length=160), nullable=True))
    op.create_index("ix_run_activity_event_heal_lookup", "run_activity_event", ["portal", "action", "created_at"])
    op.create_index(
        "uq_run_activity_event_event_key", "run_activity_event", ["event_key"], unique=True,
        postgresql_where=sa.text("event_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_run_activity_event_event_key", table_name="run_activity_event")
    op.drop_index("ix_run_activity_event_heal_lookup", table_name="run_activity_event")
    op.drop_column("run_activity_event", "action")
    op.drop_column("run_activity_event", "portal")
    op.drop_column("run_activity_event", "event_key")
    op.drop_index("uq_user_interaction_interaction_key", table_name="user_interaction")
    op.drop_index("ix_user_interaction_run_id", table_name="user_interaction")
    op.drop_column("user_interaction", "output_bindings_json")
    op.drop_column("user_interaction", "required_refs_json")
    op.drop_column("user_interaction", "agui_interrupt_json")
    op.drop_column("user_interaction", "context_json")
    op.drop_column("user_interaction", "protocol")
    op.drop_column("user_interaction", "op_id")
    op.drop_column("user_interaction", "run_id")
    op.drop_column("user_interaction", "interaction_key")
    op.drop_index("uq_recipe_one_promoted", table_name="recipe")
    op.drop_column("workflow_runtime", "roll_pending_image")
