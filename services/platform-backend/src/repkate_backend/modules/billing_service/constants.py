"""Credit-billing vocabulary and the platform price keys.

Credits are the only currency this module deals in. There is no money here: a
plan carries a price for the sales page, but nothing in the ledger is rupees.

The whole design rests on four rules:

1. Price is DATA — ``capability.credits`` for real capabilities, and
   ``plan.platform_prices_json`` for the platform's own work (a run's admission
   fee, a browser step, an assistant turn, a notification delivery).
2. Every charge stores the price it paid (``usage.unit_credits``), so a later
   catalog edit can never re-price history.
3. Balance is DERIVED from ``credit_transaction``; ``credit_account`` is a cache.
4. Idempotency is enforced by CONSTRAINT, never by a scheduler behaving —
   which is why ``source_event_id`` must be derived, never random.
"""

from __future__ import annotations

import enum
from decimal import Decimal
from typing import Final

API_PREFIX: Final = "/api/v1/billing"

# Charges are queued, never written on the run's path — see `ports.UsageQueuePort`.
USAGE_STREAM: Final = "billing:usage"
USAGE_GROUP: Final = "billing-usage-workers"
API_TAG: Final = "billing"


class SubjectType(enum.StrEnum):
    """What the usage was FOR.

    The channel is part of the subject rather than a separate column: a Slack
    turn and a WhatsApp turn differ in price precisely because they are
    different subjects, and WhatsApp carries a real provider cost.
    """

    workflow_run = "workflow_run"
    assistant_slack = "assistant_slack"
    assistant_whatsapp = "assistant_whatsapp"
    assistant_teams = "assistant_teams"
    notification_email = "notification_email"
    notification_whatsapp = "notification_whatsapp"


class BillingPeriod(enum.StrEnum):
    monthly = "monthly"
    annual = "annual"


class SubscriptionStatus(enum.StrEnum):
    trialing = "trialing"
    active = "active"
    past_due = "past_due"
    canceled = "canceled"
    expired = "expired"


LIVE_SUBSCRIPTION_STATUSES: Final = frozenset(
    {SubscriptionStatus.trialing, SubscriptionStatus.active}
)

# Every account is on a plan. An account with no subscription is enrolled on
# this one on first read, so "no plan" is a state the product never has to
# render, price or explain — and so free usage still rolls over, expires and
# appears in the ledger through the same machinery as a paid plan.
FREE_PLAN_CODE: Final = "free"


class TransactionDirection(enum.StrEnum):
    debit = "debit"
    credit = "credit"


class TransactionReason(enum.StrEnum):
    """Why the balance moved.

    ``usage_charge`` is the only reason that points at a usage row; every other
    reason is a wallet movement with no consumption behind it.
    """

    usage_charge = "usage_charge"
    plan_grant = "plan_grant"
    topup = "topup"
    promo = "promo"
    refund = "refund"
    correction = "correction"
    expiry = "expiry"


class CreditBucket(enum.StrEnum):
    """Which pot moved.

    ``granted`` is a plan allowance and expires at the credit-period boundary.
    ``purchased`` is money the customer paid and never expires — it is also
    where an overdraft sits, so the next top-up clears the debt automatically.
    """

    granted = "granted"
    purchased = "purchased"


# ── Platform price keys ───────────────────────────────────────────────────────
#
# `usage.capability_ref` is the ONE price key, for platform work as well as for
# catalog capabilities. Reserved `platform:*` refs keep it unambiguous: without
# them, a browser step and a run admission fee would both be "no capability" and
# nothing in the row would say which price applied.
PLATFORM_PREFIX: Final = "platform:"
REF_RUN_ADMISSION: Final = "platform:run_admission"
REF_BROWSER_STEP: Final = "platform:browser_step"
REF_AI_STEP: Final = "platform:ai_step"
REF_ASSISTANT_TURN: Final = "platform:assistant_turn"
REF_NOTIFICATION: Final = "platform:notification"

# Fallback when a plan's `platform_prices_json` omits a key. Deliberately
# conservative: a missing price must not silently become free, except where free
# is the intended answer (email we send ourselves).
DEFAULT_PLATFORM_PRICES: Final[dict[str, Decimal]] = {
    REF_RUN_ADMISSION: Decimal("1"),
    REF_BROWSER_STEP: Decimal("8"),
    REF_AI_STEP: Decimal("2"),
    REF_ASSISTANT_TURN: Decimal("1"),
    REF_NOTIFICATION: Decimal("0"),
}

# A WhatsApp turn or delivery costs us money at the provider, so the subject
# overrides the generic platform price.
SUBJECT_PRICE_OVERRIDES: Final[dict[tuple[str, SubjectType], Decimal]] = {
    (REF_ASSISTANT_TURN, SubjectType.assistant_whatsapp): Decimal("2"),
    (REF_NOTIFICATION, SubjectType.notification_whatsapp): Decimal("1"),
}


class SpendCategory(enum.StrEnum):
    """How spend is grouped for the burn chart.

    Derived from the capability ref rather than stored: a category is a
    presentation choice, and freezing it into every usage row would mean a
    migration the first time the chart wants a different split.
    """

    browser = "browser"
    connector = "connector"
    assistant = "assistant"
    ai = "ai"
    notification = "notification"
    run = "run"


CATEGORY_BY_REF: Final[dict[str, SpendCategory]] = {
    REF_BROWSER_STEP: SpendCategory.browser,
    REF_AI_STEP: SpendCategory.ai,
    REF_ASSISTANT_TURN: SpendCategory.assistant,
    REF_NOTIFICATION: SpendCategory.notification,
    REF_RUN_ADMISSION: SpendCategory.run,
}


def category_for(capability_ref: str) -> SpendCategory:
    """Anything that is not reserved platform work is a connector call."""
    return CATEGORY_BY_REF.get(capability_ref, SpendCategory.connector)
