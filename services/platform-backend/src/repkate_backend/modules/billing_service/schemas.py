"""Credit-billing API and internal contracts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from .constants import (
    BillingPeriod,
    CreditBucket,
    SpendCategory,
    SubjectType,
    SubscriptionStatus,
    TransactionDirection,
    TransactionReason,
)

# Credits on the WIRE, as a JSON number.
#
# Pydantic serialises Decimal as a string, which is the right default for a money
# API another system reconciles against — and wrong here. The client's types say
# `number`, so a string silently turned every threshold check into a lexicographic
# one: `"20000.00" <= "50"` is true, and a healthy balance reported itself as low.
#
# Storage and every server-side calculation stay Decimal. Only the JSON changes,
# and only on responses — requests still parse strictly as Decimal.
Credits = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


class ChargeRequest(BaseModel):
    """One unit of work to record and charge.

    ``source_event_id`` MUST be derived from the thing that happened —
    ``f"{run_id}:{step_id}"`` — never a fresh uuid per attempt. It is the only
    thing standing between a retry storm and double billing.
    """

    account_id: str
    subject_type: SubjectType
    subject_id: str | None = None
    capability_ref: str
    source_event_id: str
    # Overrides the resolved price. For corrections and for capabilities whose
    # cost genuinely varies per call; normally left unset.
    credits_override: Decimal | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChargeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    usage_id: str
    credits: Credits
    balance: Credits
    charged: bool = True
    """False when the usage was already recorded — a retry, not a second charge."""


class TopUpRequest(BaseModel):
    account_id: str
    credits: Decimal = Field(gt=0)
    source_event_id: str
    note: str | None = Field(default=None, max_length=200)


class AdjustmentRequest(BaseModel):
    """A refund or a correction, always with a reason someone can read later."""

    account_id: str
    credits: Decimal = Field(gt=0)
    reason: TransactionReason
    source_event_id: str
    note: str = Field(min_length=1, max_length=200)


class CreditAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_id: str
    balance: Credits
    balance_granted: Credits
    balance_purchased: Credits
    block_below: Credits
    low_balance_threshold: Credits
    blocked_at: datetime | None = None
    block_reason: str | None = None


class GateDecision(BaseModel):
    """Whether new work may start. Read by the run gate and the trigger tick."""

    allowed: bool
    balance: Credits
    reason: str | None = None
    low_balance: bool = False


class UsageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_type: SubjectType
    subject_id: str | None
    capability_ref: str
    credits: Credits
    unit_credits: Credits | None
    created_at: datetime


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    direction: TransactionDirection
    reason: TransactionReason
    bucket: CreditBucket
    credits: Credits
    usage_id: str | None
    note: str | None
    created_at: datetime


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    description: str
    credits_included: Credits
    credit_grant_period: BillingPeriod
    billing_period: BillingPeriod
    price_amount: Credits
    currency: str
    entitlements_json: list[str]
    is_active: bool
    sort_order: int


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    plan_id: str
    status: SubscriptionStatus
    period_start: datetime
    period_end: datetime
    credit_period_start: datetime
    credit_period_end: datetime
    cancel_at_period_end: bool


class BillingOverviewOut(BaseModel):
    """Everything the Billing screen needs in one call."""

    account: CreditAccountOut
    subscription: SubscriptionOut | None = None
    plan: PlanOut | None = None
    credits_expiring_at: datetime | None = None
    credits_expiring: Credits | None = None


class DailySpendOut(BaseModel):
    """One column of the burn chart: a day, split by what consumed the credits."""

    day: str
    total: Credits
    by_category: dict[SpendCategory, Credits]


class CapabilitySpendOut(BaseModel):
    """One bar of the breakdown."""

    capability_ref: str
    category: SpendCategory
    credits: Credits
    executions: int


class UsageSummaryOut(BaseModel):
    period_start: datetime
    period_end: datetime
    total_credits: Credits
    daily: list[DailySpendOut]
    by_capability: list[CapabilitySpendOut]
