"""add chat delta barge-in state

Revision ID: c4f1d2a9b8e7
Revises: f2a9d3e7b1c5
Create Date: 2026-06-28 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4f1d2a9b8e7"
down_revision: str | None = "f2a9d3e7b1c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversation_session",
        sa.Column("next_gen", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("conversation_session", sa.Column("active_gen_id", sa.Integer(), nullable=True))
    op.add_column(
        "conversation_session",
        sa.Column("active_run_id", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "conversation_session",
        sa.Column("active_run_class", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "conversation_session",
        sa.Column(
            "queued_turns",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("conversation_message", sa.Column("gen_id", sa.Integer(), nullable=True))
    op.add_column(
        "conversation_message",
        sa.Column("optimistic_id", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "conversation_message",
        sa.Column("status", sa.String(length=40), server_default="complete", nullable=False),
    )
    op.add_column(
        "conversation_message",
        sa.Column("stop_reason", sa.String(length=80), nullable=True),
    )
    op.create_index(
        op.f("ix_conversation_message_gen_id"),
        "conversation_message",
        ["gen_id"],
        unique=False,
    )
    op.create_index(
        "uq_conversation_message_session_optimistic_id",
        "conversation_message",
        ["session_id", "optimistic_id"],
        unique=True,
        postgresql_where=sa.text("optimistic_id IS NOT NULL"),
    )
    op.create_index(
        "uq_conversation_message_session_assistant_gen",
        "conversation_message",
        ["session_id", "gen_id"],
        unique=True,
        postgresql_where=sa.text("gen_id IS NOT NULL AND role = 'assistant'"),
    )
    op.add_column(
        "user_interaction",
        sa.Column("side_effecting", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "user_interaction",
        sa.Column("parent_run_class", sa.String(length=40), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_interaction", "parent_run_class")
    op.drop_column("user_interaction", "side_effecting")
    op.drop_index(
        "uq_conversation_message_session_assistant_gen",
        table_name="conversation_message",
    )
    op.drop_index(
        "uq_conversation_message_session_optimistic_id",
        table_name="conversation_message",
    )
    op.drop_index(op.f("ix_conversation_message_gen_id"), table_name="conversation_message")
    op.drop_column("conversation_message", "stop_reason")
    op.drop_column("conversation_message", "status")
    op.drop_column("conversation_message", "optimistic_id")
    op.drop_column("conversation_message", "gen_id")
    op.drop_column("conversation_session", "queued_turns")
    op.drop_column("conversation_session", "active_run_class")
    op.drop_column("conversation_session", "active_run_id")
    op.drop_column("conversation_session", "active_gen_id")
    op.drop_column("conversation_session", "next_gen")
