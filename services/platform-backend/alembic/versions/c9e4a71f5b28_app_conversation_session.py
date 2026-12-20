"""conversation_session learns about apps: app_id + focus_ref

An `app`-scoped session authors an app plus the workflows inside it (its
"pieces"), so the session needs to say WHICH app (`app_id`, the `workflow_id`
counterpart) and what the conversation is looking at (`focus_ref`: NULL means
the app itself, a workflow id means that piece). Focus is a column rather than
chat-history archaeology so resume reopens exactly where the user was.

Revision ID: c9e4a71f5b28
Revises: b4c9e17d2a30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e4a71f5b28"
down_revision: str | Sequence[str] | None = "b4c9e17d2a30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversation_session",
        sa.Column("app_id", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "conversation_session",
        sa.Column("focus_ref", sa.String(length=80), nullable=True),
    )
    op.create_foreign_key(
        "fk_conversation_session_app_id_product_app",
        "conversation_session",
        "product_app",
        ["app_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_conversation_session_app_id", "conversation_session", ["app_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_conversation_session_app_id", table_name="conversation_session")
    op.drop_constraint(
        "fk_conversation_session_app_id_product_app",
        "conversation_session",
        type_="foreignkey",
    )
    op.drop_column("conversation_session", "focus_ref")
    op.drop_column("conversation_session", "app_id")
