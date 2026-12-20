"""Credit-billing tables: plan, subscription, credit account, usage, transactions.

Five tables, and the split between the last two is the load-bearing one:

  ``usage``               what was consumed, and what it cost — including the
                          FREE things, which is why it may carry 0 credits
  ``credit_transaction``  every movement of the balance — including the ones
                          with no consumption behind them (grants, top-ups,
                          refunds, expiry)

Keeping them apart means neither table is full of columns for the other's job,
and the wallet ledger is not polluted with thousands of zero-credit rows from
free capabilities.
"""

from __future__ import annotations

import enum
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import AuditMixin, Base, IdMixin, TimestampMixin

from .constants import (
    BillingPeriod,
    CreditBucket,
    SubjectType,
    SubscriptionStatus,
    TransactionDirection,
    TransactionReason,
)


def _enum(enum_cls: type[enum.StrEnum], name: str) -> SAEnum:
    """String-backed enums, as everywhere else in this codebase: a native PG
    enum needs a migration to add a value, and these lists will grow."""
    return SAEnum(enum_cls, name=name, native_enum=False, validate_strings=True)


class Plan(Base, IdMixin, TimestampMixin):
    """What we sell.

    ``credits_included`` is per GRANT period, not per payment: an annual plan is
    charged once but still drips credits monthly, or the customer receives a
    year of credits on day one and burns them in week two.
    """

    __tablename__ = "billing_plan"
    __table_args__ = (UniqueConstraint("code", name="uq_billing_plan_code"),)

    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")

    credits_included: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    credit_grant_period: Mapped[BillingPeriod] = mapped_column(
        _enum(BillingPeriod, "billing_period_enum"), nullable=False
    )
    billing_period: Mapped[BillingPeriod] = mapped_column(
        _enum(BillingPeriod, "billing_period_enum"), nullable=False
    )

    price_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")

    # Prices for work that is not a catalog capability — run admission, browser
    # step, assistant turn, notification. On the plan so a cheaper plan can
    # price browser work higher; `DEFAULT_PLATFORM_PRICES` is the fallback.
    platform_prices_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    entitlements_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    # Whether unused PURCHASED credits survive a period rollover. Granted
    # credits never do — that is what makes them granted.
    carry_over_topups: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Subscription(Base, IdMixin, TimestampMixin):
    """Which plan an account is on, for one period. History is the row set.

    Two windows, not one: the PAID term and the CREDIT-grant window. They differ
    for annual plans, and rollover runs against the credit window.

    Carries no balance. A top-up must work with no active plan at all, and
    purchased credits must survive a rollover without a carry-forward job —
    neither is possible if the balance lives on a period row.
    """

    __tablename__ = "billing_subscription"
    __table_args__ = (
        Index(
            "uq_billing_subscription_live",
            "account_id",
            unique=True,
            postgresql_where=text("status IN ('trialing', 'active')"),
            sqlite_where=text("status IN ('trialing', 'active')"),
        ),
        Index("ix_billing_subscription_rollover", "account_id", "credit_period_end"),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=False
    )
    plan_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("billing_plan.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[SubscriptionStatus] = mapped_column(
        _enum(SubscriptionStatus, "billing_subscription_status_enum"),
        nullable=False,
        default=SubscriptionStatus.active,
    )

    # The paid term.
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # The grant window rollover actually runs on.
    credit_period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    credit_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # When this row issued its plan_grant — a retried rollover is then obviously
    # already done, before the unique constraint even has to say so.
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CreditAccount(Base, TimestampMixin):
    """The balance, per account, free of any period.

    A CACHE: always rebuildable by summing ``credit_transaction``. It exists
    because the gate runs on every run start and every trigger tick, and a
    SUM() over a growing ledger on that path is the wrong trade.
    """

    __tablename__ = "billing_credit_account"

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        primary_key=True,
    )

    # What the gate reads. MAY GO NEGATIVE: a run that has already sent an email
    # is allowed to finish, and the next top-up clears the debt.
    balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    # The plan allowance. This is what expires at the credit-period boundary.
    balance_granted: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    # Money the customer paid. Never expires, and where an overdraft lands.
    balance_purchased: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)

    # The floor for refusing NEW runs. A knob, so support can hand out an
    # overdraft without a deploy.
    block_below: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    low_balance_threshold: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=50
    )

    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    block_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # The transaction this balance reflects; a mismatch means drift.
    last_transaction_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)


class Usage(Base, IdMixin, AuditMixin):
    """What was consumed, and what it cost. Append-only.

    Carries no wallet fields — no direction, no bucket, no balance. A usage row
    of 0 credits is normal and wanted: free capabilities still record what they
    did, without putting a no-op row in the wallet ledger.
    """

    __tablename__ = "billing_usage"
    __table_args__ = (
        # Retry safety lives here now: the producer derives the id from the run
        # and step (`"{run_id}:{step_id}"`), so three attempts record ONE usage.
        UniqueConstraint("account_id", "source_event_id", name="uq_billing_usage_source_event"),
        Index("ix_billing_usage_subject", "subject_type", "subject_id"),
        Index("ix_billing_usage_account_created", "account_id", "created_at"),
        Index("ix_billing_usage_capability", "capability_ref"),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=False
    )
    # Null for a prepaid-only account — the case that kept the balance off the
    # subscription row in the first place.
    subscription_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("billing_subscription.id", ondelete="SET NULL"),
        nullable=True,
    )

    subject_type: Mapped[SubjectType] = mapped_column(
        _enum(SubjectType, "billing_subject_type_enum"), nullable=False
    )
    # The run, the conversation, the delivery. One column for all of them.
    subject_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)

    # THE price key: a catalog ref (`gmail:send_email`) or a reserved
    # `platform:*` ref. One column, so nothing has to infer which price applied.
    capability_ref: Mapped[str] = mapped_column(String(200), nullable=False)

    credits: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # The price in force when this was charged. The ledger IS the price history,
    # which is why no version column is needed on the capability.
    unit_credits: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    source_event_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CreditTransaction(Base, IdMixin, AuditMixin):
    """Every movement of the balance. Append-only; the source of truth.

    Mistakes are corrected with a new row, never by editing one — an edited
    ledger cannot be reconciled, and this is the table that answers "why is my
    balance −12".
    """

    __tablename__ = "billing_credit_transaction"
    __table_args__ = (
        # One usage fact can only ever produce one charge.
        Index(
            "uq_billing_txn_usage_charge",
            "usage_id",
            unique=True,
            postgresql_where=text("reason = 'usage_charge'"),
            sqlite_where=text("reason = 'usage_charge'"),
        ),
        # A retried event cannot bill twice.
        UniqueConstraint(
            "account_id", "source_event_id", "reason", name="uq_billing_txn_source_event"
        ),
        # A duplicated rollover can neither grant twice nor expire twice.
        Index(
            "uq_billing_txn_plan_grant",
            "subscription_id",
            unique=True,
            postgresql_where=text("reason = 'plan_grant'"),
            sqlite_where=text("reason = 'plan_grant'"),
        ),
        Index(
            "uq_billing_txn_expiry",
            "subscription_id",
            unique=True,
            postgresql_where=text("reason = 'expiry'"),
            sqlite_where=text("reason = 'expiry'"),
        ),
        Index("ix_billing_txn_account_created", "account_id", "created_at"),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=False
    )
    direction: Mapped[TransactionDirection] = mapped_column(
        _enum(TransactionDirection, "billing_direction_enum"), nullable=False
    )
    reason: Mapped[TransactionReason] = mapped_column(
        _enum(TransactionReason, "billing_reason_enum"), nullable=False
    )
    bucket: Mapped[CreditBucket] = mapped_column(
        _enum(CreditBucket, "billing_bucket_enum"), nullable=False
    )
    # Always positive; `direction` carries the sign, because a signed number is
    # the thing people misread at 2am.
    credits: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    usage_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("billing_usage.id", ondelete="SET NULL"), nullable=True
    )
    subscription_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("billing_subscription.id", ondelete="SET NULL"),
        nullable=True,
    )

    source_event_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    # Support's reason for a correction or refund, shown verbatim to the customer.
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
