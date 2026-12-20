"""drop workflow_sandbox + the dead subscription/sync tables

Six tables whose owning code no longer exists:

``workflow_sandbox`` was the per-workflow container registry for the provisioning
subsystem (reuse-if-healthy, roll, reconcile). Runs no longer provision — a
``start_run`` lands on the workflow's durable command stream and is claimed by
whatever runtime is available — so the whole subsystem was removed and this
registry has no reader.

``plan`` / ``plan_feature`` / ``account_subscription`` / ``account_usage_limit``
are leftovers from the subscription_service → billing_service merge. Billing's
service and repository never referenced them; ``billing_subscription``,
``billing_usage_limit`` and ``usage_ledger_entry`` are the live set.

``runtime_capability_sync_log`` audited runtime-image catalog syncs. The catalog
is hand-curated now (capability_providers / capability_providers_action), so
nothing writes or reads it.

Dev database — dropped outright, no data migration.

Revision ID: a4f1c72b9e30
Revises: d086b5156c2e
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a4f1c72b9e30"
down_revision: str | Sequence[str] | None = "d086b5156c2e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.drop_table("workflow_sandbox")
    # Child before parent: account_usage_limit -> account_subscription -> plan.
    op.drop_table("account_usage_limit")
    op.drop_table("account_subscription")
    op.drop_table("plan_feature")
    op.drop_table("plan")
    op.drop_table("runtime_capability_sync_log")


def downgrade() -> None:
    op.create_table(
        "runtime_capability_sync_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("image_ref", sa.String(1000), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("runtime_version", sa.String(80), nullable=False),
        sa.Column("map_version", sa.String(40), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("entries_json", _JSON, nullable=True),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_runtime_capability_sync_log_digest", "runtime_capability_sync_log", ["digest"]
    )
    op.create_index(
        "ix_runtime_capability_sync_log_received_at",
        "runtime_capability_sync_log",
        ["received_at"],
    )

    op.create_table(
        "plan",
        sa.Column("id", sa.String(80), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_plan_code"),
    )
    op.create_table(
        "plan_feature",
        sa.Column("id", sa.String(80), nullable=False),
        sa.Column("plan_id", sa.String(80), nullable=False),
        sa.Column("feature_key", sa.String(80), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("limit_json", sa.JSON(), nullable=True),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["plan_id"], ["plan.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("plan_id", "feature_key", name="uq_plan_feature_key"),
    )
    op.create_table(
        "account_subscription",
        sa.Column("id", sa.String(80), nullable=False),
        sa.Column("account_id", sa.String(80), nullable=False),
        sa.Column("plan_id", sa.String(80), nullable=True),
        sa.Column("plan_code", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("entitlements_json", sa.JSON(), nullable=True),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["plan_id"], ["plan.id"]),
    )
    op.create_table(
        "account_usage_limit",
        sa.Column("id", sa.String(80), nullable=False),
        sa.Column("subscription_id", sa.String(80), nullable=False),
        sa.Column("limit_key", sa.String(80), nullable=False),
        sa.Column("quantity_limit", sa.Numeric(18, 4), nullable=True),
        sa.Column("unit", sa.String(40), nullable=True),
        sa.Column("enforced", sa.Boolean(), nullable=False, server_default="true"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["subscription_id"], ["account_subscription.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "workflow_sandbox",
        sa.Column("id", sa.String(80), nullable=False),
        sa.Column("account_id", sa.String(80), nullable=False),
        sa.Column("workflow_id", sa.String(80), nullable=False),
        sa.Column("workflow_version_id", sa.String(80), nullable=True),
        sa.Column("backend", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("handle", sa.String(200), nullable=True),
        sa.Column("handle_kind", sa.String(20), nullable=True),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("runtime_version", sa.String(80), nullable=True),
        sa.Column("image", sa.String(200), nullable=True),
        sa.Column("workflow_json_schema_version", sa.String(40), nullable=True),
        sa.Column("profile_ref", sa.String(200), nullable=True),
        sa.Column("endpoint", sa.String(500), nullable=True),
        sa.Column("workspace_path", sa.String(500), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("idle_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("roll_pending_image", sa.String(200), nullable=True),
        sa.Column("labels_json", _JSON, nullable=False, server_default="{}"),
        sa.Column("metadata_json", _JSON, nullable=False, server_default="{}"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_workflow_sandbox"),
        sa.UniqueConstraint(
            "workflow_id", "workflow_version_id", "backend", name="uq_workflow_sandbox_version"
        ),
    )
    op.create_index("ix_workflow_sandbox_account_id", "workflow_sandbox", ["account_id"])
    op.create_index("ix_workflow_sandbox_status", "workflow_sandbox", ["status"])
    op.create_index("ix_workflow_sandbox_idle_since", "workflow_sandbox", ["idle_since"])
    op.create_index(
        "ix_workflow_sandbox_last_heartbeat_at", "workflow_sandbox", ["last_heartbeat_at"]
    )
    op.create_index(
        "ix_workflow_sandbox_workflow_version_id", "workflow_sandbox", ["workflow_version_id"]
    )


def _audit_columns() -> list[sa.Column]:
    """The IdMixin/TimestampMixin trailer every one of these tables carried."""
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("created_by", sa.String(80), nullable=True),
        sa.Column("updated_by", sa.String(80), nullable=True),
    ]
