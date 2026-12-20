"""Boundaries billing depends on, and the one it offers.

Billing must never sit on a run's hot path. A step that finished should not wait
on a wallet row lock to report that it finished, so the producer's only job is
`enqueue_charge` — a publish — and every database write happens later, in the
drain loop.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from .constants import CreditBucket, SubjectType, SubscriptionStatus, TransactionReason
from .models import CreditAccount, CreditTransaction, Plan, Subscription, Usage


class BillingRepositoryPort(Protocol):
    async def get_account(self, account_id: str) -> CreditAccount | None: ...

    async def ensure_account(self, account_id: str) -> CreditAccount: ...

    async def get_live_subscription(self, account_id: str) -> Subscription | None: ...

    async def get_plan(self, plan_id: str) -> Plan | None: ...

    async def get_plan_by_code(self, code: str) -> Plan | None: ...

    async def list_plans(self, *, active_only: bool = True) -> list[Plan]: ...

    async def create_subscription(
        self,
        *,
        account_id: str,
        plan_id: str,
        period_start: datetime,
        period_end: datetime,
        credit_period_start: datetime,
        credit_period_end: datetime,
        status: SubscriptionStatus = ...,
    ) -> Subscription: ...

    async def get_usage_by_source(
        self, account_id: str, source_event_id: str
    ) -> Usage | None: ...

    async def list_usage(
        self, account_id: str, *, limit: int = 50, offset: int = 0
    ) -> list[Usage]: ...

    async def list_transactions(
        self, account_id: str, *, limit: int = 50, offset: int = 0
    ) -> list[CreditTransaction]: ...

    async def record_charge(
        self,
        *,
        account_id: str,
        subscription_id: str | None,
        subject_type: SubjectType,
        subject_id: str | None,
        capability_ref: str,
        credits: Decimal,
        unit_credits: Decimal | None,
        source_event_id: str,
        metadata: dict[str, object],
    ) -> tuple[Usage, bool]: ...

    async def add_credits(
        self,
        *,
        account_id: str,
        credits: Decimal,
        reason: TransactionReason,
        bucket: CreditBucket,
        source_event_id: str,
        subscription_id: str | None = None,
        note: str | None = None,
    ) -> CreditTransaction | None: ...

    async def expire_granted(
        self, *, account_id: str, subscription_id: str, source_event_id: str
    ) -> CreditTransaction | None: ...

    async def close_and_open_period(
        self, *, subscription: Subscription, next_start: datetime, next_end: datetime
    ) -> Subscription: ...

    async def set_cancel_at_period_end(
        self, subscription_id: str, *, canceled: bool
    ) -> Subscription | None: ...

    async def mark_granted(self, subscription_id: str, when: datetime) -> None: ...

    async def summarize_by_day(
        self, account_id: str, *, start: datetime, end: datetime
    ) -> list[tuple[Any, str, Decimal, int]]: ...

    async def summarize_by_capability(
        self, account_id: str, *, start: datetime, end: datetime
    ) -> list[tuple[str, Decimal, int]]: ...


class CapabilityPricePort(Protocol):
    """Reads `capability.credits`.

    A port rather than a direct query: the catalog belongs to
    ``workflow_service`` and billing must not reach into another module's
    tables. Implemented by an adapter at assembly time.
    """

    async def get_capability_credits(self, capability_ref: str) -> Decimal | None: ...


class UsageQueuePort(Protocol):
    """Where charges go instead of straight to the database.

    Narrower than the shared ``QueuePort`` on purpose: producers can publish and
    nothing else, so a caller cannot accidentally consume or ack.
    """

    async def publish(
        self, stream: str, message: dict[str, Any], idempotency_key: str
    ) -> str: ...
