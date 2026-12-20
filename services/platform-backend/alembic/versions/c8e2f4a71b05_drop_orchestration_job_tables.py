"""drop workflow_orchestration_job and workflow_orchestration_event

Publishing streams its progress straight to the caller, so there is no job to
record and nothing polls for one. What these tables answered — "did it deploy,
and why not" — is answered by `workflow_runtime` (status, attempt_count,
last_error) and its `runtime_event` audit trail, written by the layer that
actually performs the work.

Dropped in dependency order: the event table's FK points at the job table.

Revision ID: c8e2f4a71b05
Revises: b4d9e1f7a203
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c8e2f4a71b05"
down_revision: str | None = "b4d9e1f7a203"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index(
        "ix_workflow_orchestration_event_job_created",
        table_name="workflow_orchestration_event",
    )
    op.drop_index(
        op.f("ix_workflow_orchestration_event_event_type"),
        table_name="workflow_orchestration_event",
    )
    op.drop_table("workflow_orchestration_event")

    op.drop_index(
        "ix_workflow_orchestration_workflow", table_name="workflow_orchestration_job"
    )
    op.drop_index(
        op.f("ix_workflow_orchestration_job_status"),
        table_name="workflow_orchestration_job",
    )
    op.drop_index(
        op.f("ix_workflow_orchestration_job_phase"),
        table_name="workflow_orchestration_job",
    )
    op.drop_index(
        "ix_workflow_orchestration_account_user", table_name="workflow_orchestration_job"
    )
    op.drop_table("workflow_orchestration_job")


def downgrade() -> None:
    """Recreates the schema, not the rows — the data is gone."""
    op.create_table(
        "workflow_orchestration_job",
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("user_id", sa.String(length=80), nullable=False),
        sa.Column("session_id", sa.String(length=80), nullable=True),
        sa.Column("workflow_id", sa.String(length=80), nullable=False),
        sa.Column("ref_id", sa.String(length=160), nullable=False),
        sa.Column("trace_id", sa.String(length=80), nullable=False),
        sa.Column(
            "phase",
            sa.Enum(
                "queued", "composing", "assembling", "validating", "awaiting_input",
                "provisioning", "scheduling", "notifying", "completed", "failed",
                name="workflow_orchestration_phase_enum", native_enum=False,
            ),
            server_default="queued",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "queued", "running", "awaiting_input", "completed", "failed",
                name="workflow_orchestration_status_enum", native_enum=False,
            ),
            server_default="queued",
            nullable=False,
        ),
        sa.Column("current_step", sa.String(length=200), nullable=True),
        sa.Column("error", sa.String(length=2000), nullable=True),
        sa.Column("inputs_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("workflow_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "requirements_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column("schedule_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("runtime_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["account.id"],
            name=op.f("fk_workflow_orchestration_job_account_id_account"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["user.id"],
            name=op.f("fk_workflow_orchestration_job_user_id_user"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflow.id"],
            name=op.f("fk_workflow_orchestration_job_workflow_id_workflow"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_orchestration_job")),
    )
    op.create_index(
        "ix_workflow_orchestration_account_user",
        "workflow_orchestration_job",
        ["account_id", "user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_orchestration_job_phase"),
        "workflow_orchestration_job",
        ["phase"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_orchestration_job_status"),
        "workflow_orchestration_job",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_workflow_orchestration_workflow",
        "workflow_orchestration_job",
        ["workflow_id"],
        unique=False,
    )

    op.create_table(
        "workflow_orchestration_event",
        sa.Column("orchestration_job_id", sa.String(length=80), nullable=False),
        sa.Column("event_id", sa.String(length=80), nullable=False),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column("phase", sa.String(length=80), nullable=False),
        sa.Column("detail", sa.String(length=2000), nullable=True),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["orchestration_job_id"],
            ["workflow_orchestration_job.id"],
            name=op.f(
                "fk_workflow_orchestration_event_orchestration_job_id_workflow_orchestration_job"
            ),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_orchestration_event")),
        sa.UniqueConstraint(
            "event_id", name=op.f("uq_workflow_orchestration_event_event_id")
        ),
    )
    op.create_index(
        op.f("ix_workflow_orchestration_event_event_type"),
        "workflow_orchestration_event",
        ["event_type"],
        unique=False,
    )
    op.create_index(
        "ix_workflow_orchestration_event_job_created",
        "workflow_orchestration_event",
        ["orchestration_job_id", "created_at"],
        unique=False,
    )
