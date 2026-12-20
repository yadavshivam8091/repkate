"""Credit billing: pricing, charging, granting, rollover, and the gate.

Two behaviours are deliberate and worth stating up front, because both look
like bugs to anyone expecting a conventional prepaid system:

1. **A balance may go negative.** The gate stops NEW work; it never kills work
   in flight. A run that has already sent an email or filed a return must be
   allowed to finish — a half-applied workflow is worse for the customer than a
   small overdraft, and there are no reservations to make it otherwise.

2. **Rollover is lazy.** Expiry and the next grant happen on the next read that
   notices the period has ended, not on a cron firing at midnight. A late or
   failed job would otherwise let someone spend expired credits, or block an
   account that should have been re-granted. The nightly sweep is hygiene for
   idle accounts, not the mechanism.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import UTC, datetime
from decimal import Decimal

from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import get_logger

from .constants import (
    FREE_PLAN_CODE,
    USAGE_STREAM,
    BillingPeriod,
    CreditBucket,
    SubjectType,
    TransactionReason,
    category_for,
)
from .exceptions import BillingValidationError, NoSubscriptionError
from .models import CreditAccount, Plan, Subscription, Usage
from .ports import BillingRepositoryPort, CapabilityPricePort, UsageQueuePort
from .pricing import capability_price, is_platform_ref, platform_price
from .schemas import (
    AdjustmentRequest,
    BillingOverviewOut,
    CapabilitySpendOut,
    ChargeOut,
    ChargeRequest,
    CreditAccountOut,
    DailySpendOut,
    GateDecision,
    PlanOut,
    SubscriptionOut,
    TopUpRequest,
    UsageSummaryOut,
)

log = get_logger(__name__)


class BillingService(BaseService):
    def __init__(
        self,
        repository: BillingRepositoryPort,
        capability_prices: CapabilityPricePort | None = None,
        queue: UsageQueuePort | None = None,
    ) -> None:
        self._repo = repository
        # Optional so billing can run before the catalog is wired; a missing
        # port means catalog capabilities price at 0 rather than crashing a run.
        self._capabilities = capability_prices
        # Optional so a test or a single-process dev run can charge inline.
        self._queue = queue

    # ── the gate ─────────────────────────────────────────────────────────────

    async def can_start(self, account_id: str) -> GateDecision:
        """May new work start? Read by the run gate and by every trigger tick.

        Cheap on purpose: one indexed read of a cached balance, plus a rollover
        only on the boundary.
        """
        account = await self._rolled_account(account_id)
        allowed = account.balance > account.block_below
        return GateDecision(
            allowed=allowed,
            balance=account.balance,
            reason=None if allowed else (account.block_reason or "No credits left"),
            low_balance=allowed and account.balance <= account.low_balance_threshold,
        )

    # ── charging ─────────────────────────────────────────────────────────────

    async def enqueue_charge(self, request: ChargeRequest) -> bool:
        """What the ENGINE calls when a step finishes. Publishes and returns.

        No wallet lock, no ledger write, no transaction on the run's path — a
        step reporting that it finished must not wait on billing, and billing
        being slow or down must not slow or stop a run. The drain loop does the
        writes later.

        Returns False when there is no queue configured, in which case the
        caller should fall back to `charge()` — that is the dev/test path, and
        it is inline on purpose so a single process still bills correctly.
        """
        if self._queue is None:
            return False
        await self._queue.publish(
            USAGE_STREAM,
            {
                "account_id": request.account_id,
                "subject_type": request.subject_type.value,
                "subject_id": request.subject_id,
                "capability_ref": request.capability_ref,
                "source_event_id": request.source_event_id,
                "metadata": request.metadata,
            },
            # The queue dedupes on this too, so a double publish is absorbed
            # before it ever reaches the database.
            idempotency_key=f"usage:{request.account_id}:{request.source_event_id}",
        )
        return True

    async def charge(self, request: ChargeRequest) -> ChargeOut:
        """Record one unit of work and debit its price. Called by the DRAIN LOOP.

        Producers should call `enqueue_charge` instead — this is the end of the
        pipeline, not the entry point.

        Never raises for insufficient credit: by the time this is called the
        work has already happened, and refusing to record it would lose the
        fact, not the cost.
        """
        account = await self._rolled_account(request.account_id)
        subscription = await self._repo.get_live_subscription(request.account_id)
        price = await self._resolve_price(request, subscription)
        credits = request.credits_override if request.credits_override is not None else price

        usage, charged = await self._repo.record_charge(
            account_id=request.account_id,
            subscription_id=subscription.id if subscription else None,
            subject_type=request.subject_type,
            subject_id=request.subject_id,
            capability_ref=request.capability_ref,
            credits=credits,
            unit_credits=price,
            source_event_id=request.source_event_id,
            metadata=request.metadata,
        )

        fresh = await self._repo.get_account(request.account_id) or account
        log.info(
            "billing_charge_recorded" if charged else "billing_charge_deduplicated",
            account_id=request.account_id,
            capability_ref=request.capability_ref,
            subject_type=request.subject_type.value,
            credits=str(credits),
            balance=str(fresh.balance),
        )
        return ChargeOut(
            usage_id=usage.id, credits=usage.credits, balance=fresh.balance, charged=charged
        )

    async def _resolve_price(
        self, request: ChargeRequest, subscription: Subscription | None
    ) -> Decimal:
        if is_platform_ref(request.capability_ref):
            plan = await self._plan_for(subscription)
            return platform_price(
                request.capability_ref,
                request.subject_type,
                plan.platform_prices_json if plan else None,
            )
        credits = (
            await self._capabilities.get_capability_credits(request.capability_ref)
            if self._capabilities
            else None
        )
        return capability_price(credits)

    # ── credits in ───────────────────────────────────────────────────────────

    async def top_up(self, request: TopUpRequest) -> CreditAccountOut:
        """Purchased credits. They never expire, and they land in the bucket an
        overdraft sits in — so a top-up clears any debt before adding balance."""
        await self._repo.ensure_account(request.account_id)
        await self._repo.add_credits(
            account_id=request.account_id,
            credits=request.credits,
            reason=TransactionReason.topup,
            bucket=CreditBucket.purchased,
            source_event_id=request.source_event_id,
            note=request.note,
        )
        return await self.get_account(request.account_id)

    async def adjust(self, request: AdjustmentRequest) -> CreditAccountOut:
        """A refund or a correction — always with a note, because the customer
        will ask why their balance moved and support needs an answer."""
        await self._repo.ensure_account(request.account_id)
        await self._repo.add_credits(
            account_id=request.account_id,
            credits=request.credits,
            reason=request.reason,
            bucket=CreditBucket.purchased,
            source_event_id=request.source_event_id,
            note=request.note,
        )
        return await self.get_account(request.account_id)

    # ── reads for the UI ─────────────────────────────────────────────────────

    async def get_account(self, account_id: str) -> CreditAccountOut:
        account = await self._rolled_account(account_id)
        return CreditAccountOut.model_validate(account)

    async def overview(self, account_id: str) -> BillingOverviewOut:
        account = await self._rolled_account(account_id)
        subscription = await self._repo.get_live_subscription(account_id)
        plan = await self._plan_for(subscription)
        return BillingOverviewOut(
            account=CreditAccountOut.model_validate(account),
            subscription=SubscriptionOut.model_validate(subscription) if subscription else None,
            plan=PlanOut.model_validate(plan) if plan else None,
            # Shown as a SECOND number in the UI, never merged into the balance:
            # a single figure makes expiry feel like a bug when it happens.
            credits_expiring_at=subscription.credit_period_end if subscription else None,
            credits_expiring=account.balance_granted if subscription else None,
        )

    async def list_usage(self, account_id: str, *, limit: int = 50, offset: int = 0) -> list[Usage]:
        return await self._repo.list_usage(account_id, limit=limit, offset=offset)

    async def list_transactions(self, account_id: str, *, limit: int = 50, offset: int = 0):
        return await self._repo.list_transactions(account_id, limit=limit, offset=offset)

    async def list_plans(self) -> list[Plan]:
        return await self._repo.list_plans()

    async def usage_summary(
        self, account_id: str, *, start: datetime, end: datetime
    ) -> UsageSummaryOut:
        """The burn chart and the breakdown, from two GROUP BYs.

        Half-open `[start, end)` in UTC, like every other period calculation
        here — a day that belongs to two windows is a reconciliation bug.
        """
        rows = await self._repo.summarize_by_day(account_id, start=start, end=end)
        per_day: dict[str, dict[str, Decimal]] = {}
        for day, capability_ref, credits, _count in rows:
            key = day if isinstance(day, str) else day.isoformat()
            bucket = per_day.setdefault(key, {})
            category = category_for(capability_ref).value
            bucket[category] = bucket.get(category, Decimal(0)) + credits

        daily = [
            DailySpendOut(
                day=day,
                total=sum(values.values(), Decimal(0)),
                by_category=values,  # type: ignore[arg-type]
            )
            for day, values in sorted(per_day.items())
        ]

        capability_rows = await self._repo.summarize_by_capability(
            account_id, start=start, end=end
        )
        by_capability = [
            CapabilitySpendOut(
                capability_ref=ref,
                category=category_for(ref),
                credits=credits,
                executions=count,
            )
            for ref, credits, count in capability_rows
        ]

        return UsageSummaryOut(
            period_start=start,
            period_end=end,
            total_credits=sum((row.total for row in daily), Decimal(0)),
            daily=daily,
            by_capability=by_capability,
        )

    # ── plan changes ─────────────────────────────────────────────────────────

    async def set_cancellation(self, account_id: str, *, canceled: bool) -> SubscriptionOut:
        """Stop or resume renewal at the end of the paid term.

        This is the half of a cancellation WE own — the entitlement. The mandate
        that takes the money lives at the payment provider and can only be
        stopped through its API, so a caller with a provider wired must cancel
        there first and let its webhook land here. Flipping this flag alone would
        end the plan while the debit kept happening.

        Nothing is deleted and no credits move: the account keeps its allowance
        until ``credit_period_end``, the existing rollover then expires the
        granted bucket, purchased credits survive untouched, and the next read
        drops the account back to the free plan.
        """
        subscription = await self._repo.get_live_subscription(account_id)
        if subscription is None:
            raise NoSubscriptionError("This account has no live subscription")

        plan = await self._plan_for(subscription)
        if canceled and (plan is None or plan.price_amount <= 0):
            # Nothing recurs on a free plan, so there is nothing to cancel. Said
            # plainly rather than silently flagging a row that renews at ₹0.
            raise BillingValidationError("The free plan has nothing to cancel")

        updated = await self._repo.set_cancel_at_period_end(subscription.id, canceled=canceled)
        if updated is None:
            raise NoSubscriptionError("This account has no live subscription")
        log.info(
            "billing_cancellation_set",
            account_id=account_id,
            subscription_id=updated.id,
            canceled=canceled,
        )
        return SubscriptionOut.model_validate(updated)

    # ── rollover ─────────────────────────────────────────────────────────────

    async def _rolled_account(self, account_id: str) -> CreditAccount:
        """Read the balance, rolling the credit period over first if it ended.

        This is the self-healing part: whatever the scheduler did or failed to
        do, the next read makes the state correct.
        """
        account = await self._repo.ensure_account(account_id)
        subscription = await self._repo.get_live_subscription(account_id)
        if subscription is None:
            # Nobody is planless. Enrolling on the free plan here rather than at
            # signup means an account that predates billing, or missed a hook,
            # still gets its allowance the first time anything reads its balance.
            subscription = await self._enrol_free(account_id)
            if subscription is None:
                return account
        if datetime.now(UTC) < _aware(subscription.credit_period_end):
            if subscription.granted_at is None:
                await self._grant_for(subscription)
                return await self._repo.get_account(account_id) or account
            return account

        await self._roll_over(subscription)
        return await self._repo.get_account(account_id) or account

    async def _roll_over(self, subscription: Subscription) -> None:
        """Expire the granted bucket, open the next window, grant again.

        Every step is idempotent by constraint, so a duplicated or half-finished
        rollover converges on the same state instead of granting twice.
        """
        await self._repo.expire_granted(
            account_id=subscription.account_id,
            subscription_id=subscription.id,
            source_event_id=f"{subscription.id}:expiry",
        )
        plan = await self._plan_for(subscription)
        period = plan.credit_grant_period if plan else BillingPeriod.monthly
        start = _aware(subscription.credit_period_end)
        nxt = await self._repo.close_and_open_period(
            subscription=subscription,
            next_start=start,
            next_end=_advance(start, period),
        )
        await self._grant_for(nxt)
        log.info(
            "billing_period_rolled",
            account_id=subscription.account_id,
            from_subscription=subscription.id,
            to_subscription=nxt.id,
        )

    async def _grant_for(self, subscription: Subscription) -> None:
        plan = await self._plan_for(subscription)
        if plan is None or plan.credits_included <= 0:
            return
        applied = await self._repo.add_credits(
            account_id=subscription.account_id,
            credits=plan.credits_included,
            reason=TransactionReason.plan_grant,
            bucket=CreditBucket.granted,
            source_event_id=f"{subscription.id}:plan_grant",
            subscription_id=subscription.id,
            note=f"{plan.name} allowance",
        )
        if applied is not None:
            await self._repo.mark_granted(subscription.id, datetime.now(UTC))

    async def _enrol_free(self, account_id: str) -> Subscription | None:
        """Put an account with no subscription on the free plan.

        Returns None when no free plan is published — billing then behaves as
        prepaid-only rather than failing the read, which is what a deployment
        that has not seeded plans yet should do.
        """
        plan = await self._repo.get_plan_by_code(FREE_PLAN_CODE)
        if plan is None:
            return None
        now = datetime.now(UTC)
        subscription = await self._repo.create_subscription(
            account_id=account_id,
            plan_id=plan.id,
            period_start=now,
            period_end=_advance(now, plan.billing_period),
            credit_period_start=now,
            credit_period_end=_advance(now, plan.credit_grant_period),
        )
        log.info("billing_free_plan_enrolled", account_id=account_id, plan=plan.code)
        return subscription

    async def _plan_for(self, subscription: Subscription | None) -> Plan | None:
        if subscription is None:
            return None
        return await self._repo.get_plan(subscription.plan_id)


def _aware(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; treat them as UTC rather than letting
    a comparison raise in the middle of a rollover."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _advance(start: datetime, period: BillingPeriod) -> datetime:
    """The next window boundary, clamped for short months.

    Anchored on the original day of month, so a 31 Jan subscription does not
    drift permanently to the 28th after one February.
    """
    if period == BillingPeriod.annual:
        return start.replace(year=start.year + 1)
    year = start.year + (start.month // 12)
    month = start.month % 12 + 1
    day = min(start.day, monthrange(year, month)[1])
    return start.replace(year=year, month=month, day=day)


# Subject helpers, so callers do not hand-build enum values at call sites.
ASSISTANT_SUBJECTS: dict[str, SubjectType] = {
    "slack": SubjectType.assistant_slack,
    "whatsapp": SubjectType.assistant_whatsapp,
    "teams": SubjectType.assistant_teams,
}
