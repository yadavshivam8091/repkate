"""credit billing: plan, subscription, credit account, usage, transactions

Replaces the unwired meter-based billing tables with a credit model:

  billing_plan                what we sell, and the price of platform work
  billing_subscription        which plan, which period — no balance, on purpose
  billing_credit_account      the balance, per ACCOUNT, free of any period
  billing_usage               what was consumed (may be free)
  billing_credit_transaction  every movement of the balance

`usage_ledger_entry` and `billing_usage_limit` are dropped: nothing wrote to
them (the consumer was never wired), so there is no production data to migrate.
The old `billing_subscription` is dropped and recreated with the credit-period
columns; same reasoning.

Revision ID: c2d8e14f7b60
Revises: b1a7c05d9e30
Create Date: 2026-08-20 00:10:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2d8e14f7b60"
down_revision: str | Sequence[str] | None = "b1a7c05d9e30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ── out with the meter model ─────────────────────────────────────────────
    op.drop_table("billing_usage_limit")
    op.drop_table("usage_ledger_entry")
    op.drop_table("billing_subscription")

    # ── plan ─────────────────────────────────────────────────────────────────
    op.create_table(
        "billing_plan",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("credits_included", sa.Numeric(12, 2), nullable=False),
        sa.Column("credit_grant_period", sa.String(length=20), nullable=False),
        sa.Column("billing_period", sa.String(length=20), nullable=False),
        sa.Column("price_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
        sa.Column("platform_prices_json", sa.JSON(), nullable=False),
        sa.Column("entitlements_json", sa.JSON(), nullable=False),
        sa.Column(
            "carry_over_topups", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_billing_plan_code"),
    )

    # ── subscription ─────────────────────────────────────────────────────────
    op.create_table(
        "billing_subscription",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("plan_id", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("credit_period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("credit_period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "cancel_at_period_end", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("canceled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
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
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["billing_plan.id"], ondelete="RESTRICT"),
    )
    # Two live subscriptions on one account must be impossible, not unlikely.
    op.create_index(
        "uq_billing_subscription_live",
        "billing_subscription",
        ["account_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('trialing', 'active')"),
    )
    op.create_index(
        "ix_billing_subscription_rollover",
        "billing_subscription",
        ["account_id", "credit_period_end"],
    )

    # ── credit account ───────────────────────────────────────────────────────
    op.create_table(
        "billing_credit_account",
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("balance", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("balance_granted", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("balance_purchased", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("block_below", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("low_balance_threshold", sa.Numeric(12, 2), nullable=False, server_default="50"),
        sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("block_reason", sa.String(length=200), nullable=True),
        sa.Column("last_transaction_id", sa.String(length=80), nullable=True),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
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
        sa.PrimaryKeyConstraint("account_id"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
    )

    # ── usage ────────────────────────────────────────────────────────────────
    op.create_table(
        "billing_usage",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("subscription_id", sa.String(length=80), nullable=True),
        sa.Column("subject_type", sa.String(length=40), nullable=False),
        sa.Column("subject_id", sa.String(length=80), nullable=True),
        sa.Column("capability_ref", sa.String(length=200), nullable=False),
        sa.Column("credits", sa.Numeric(12, 2), nullable=False),
        sa.Column("unit_credits", sa.Numeric(12, 2), nullable=True),
        sa.Column("source_event_id", sa.String(length=80), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subscription_id"], ["billing_subscription.id"], ondelete="SET NULL"
        ),
        # Retry safety: the producer derives the id from run + step, so three
        # attempts record one usage.
        sa.UniqueConstraint("account_id", "source_event_id", name="uq_billing_usage_source_event"),
    )
    op.create_index("ix_billing_usage_subject", "billing_usage", ["subject_type", "subject_id"])
    op.create_index(
        "ix_billing_usage_account_created", "billing_usage", ["account_id", "created_at"]
    )
    op.create_index("ix_billing_usage_capability", "billing_usage", ["capability_ref"])

    # ── credit transaction ───────────────────────────────────────────────────
    op.create_table(
        "billing_credit_transaction",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("direction", sa.String(length=10), nullable=False),
        sa.Column("reason", sa.String(length=20), nullable=False),
        sa.Column("bucket", sa.String(length=12), nullable=False),
        sa.Column("credits", sa.Numeric(12, 2), nullable=False),
        sa.Column("usage_id", sa.String(length=80), nullable=True),
        sa.Column("subscription_id", sa.String(length=80), nullable=True),
        sa.Column("source_event_id", sa.String(length=80), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(length=80), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["usage_id"], ["billing_usage.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["subscription_id"], ["billing_subscription.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint(
            "account_id", "source_event_id", "reason", name="uq_billing_txn_source_event"
        ),
    )
    # One usage fact can only ever produce one charge.
    op.create_index(
        "uq_billing_txn_usage_charge",
        "billing_credit_transaction",
        ["usage_id"],
        unique=True,
        postgresql_where=sa.text("reason = 'usage_charge'"),
    )
    # A duplicated rollover can neither grant twice nor expire twice.
    op.create_index(
        "uq_billing_txn_plan_grant",
        "billing_credit_transaction",
        ["subscription_id"],
        unique=True,
        postgresql_where=sa.text("reason = 'plan_grant'"),
    )
    op.create_index(
        "uq_billing_txn_expiry",
        "billing_credit_transaction",
        ["subscription_id"],
        unique=True,
        postgresql_where=sa.text("reason = 'expiry'"),
    )
    op.create_index(
        "ix_billing_txn_account_created",
        "billing_credit_transaction",
        ["account_id", "created_at"],
    )

    # ── per-capability price ─────────────────────────────────────────────────
    # On `capability_providers_action`, which is already unique on
    # (capability_ref, version) — so a pricier v2 never re-prices v1, with no
    # version column needed anywhere in billing.
    #
    # Default 0 so platform, webhook and utility capabilities stay free without
    # a backfill; a paid capability is priced by editing its catalog row.
    op.add_column(
        "capability_providers_action",
        sa.Column("credits", sa.Numeric(12, 2), nullable=False, server_default="0"),
    )
    op.add_column(
        "capability_providers_action",
        sa.Column("credits_note", sa.String(length=200), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("capability_providers_action", "credits_note")
    op.drop_column("capability_providers_action", "credits")
    op.drop_table("billing_credit_transaction")
    op.drop_table("billing_usage")
    op.drop_table("billing_credit_account")
    op.drop_table("billing_subscription")
    op.drop_table("billing_plan")
