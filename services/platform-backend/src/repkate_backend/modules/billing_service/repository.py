"""Persistence for credit billing.

The rule this file exists to enforce: **a balance never moves without a ledger
row, and never in a different transaction.** Every write below opens one
session, locks the credit account `FOR UPDATE`, inserts the ledger row, updates
the cached balance, and commits — so two runs finishing in the same millisecond
cannot lose an update, and a crash can never leave the cache disagreeing with
the ledger.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseRepository

from .constants import (
    LIVE_SUBSCRIPTION_STATUSES,
    CreditBucket,
    SubjectType,
    SubscriptionStatus,
    TransactionDirection,
    TransactionReason,
)
from .models import CreditAccount, CreditTransaction, Plan, Subscription, Usage
from .pricing import split_debit


class BillingRepository(BaseRepository):
    # ── reads ────────────────────────────────────────────────────────────────

    async def get_account(self, account_id: str) -> CreditAccount | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(CreditAccount).where(CreditAccount.account_id == account_id)
            )
            return result.scalar_one_or_none()

    async def ensure_account(self, account_id: str) -> CreditAccount:
        """A credit account is created on first sight rather than at signup.

        Signup lives in another module; making billing depend on it firing would
        mean an account that somehow missed the hook can never be charged.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(CreditAccount).where(CreditAccount.account_id == account_id)
            )
            row = result.scalar_one_or_none()
            if row is not None:
                return row
            row = CreditAccount(account_id=account_id)
            session.add(row)
            try:
                await session.commit()
            except IntegrityError:
                # Two first-sights raced; the other one won and that is fine.
                await session.rollback()
                result = await session.execute(
                    select(CreditAccount).where(CreditAccount.account_id == account_id)
                )
                return result.scalar_one()
            await session.refresh(row)
            return row

    async def get_live_subscription(self, account_id: str) -> Subscription | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Subscription)
                .where(
                    Subscription.account_id == account_id,
                    Subscription.status.in_(list(LIVE_SUBSCRIPTION_STATUSES)),
                )
                .order_by(Subscription.credit_period_end.desc())
            )
            return result.scalars().first()

    async def get_plan(self, plan_id: str) -> Plan | None:
        async with self._session_factory() as session:
            result = await session.execute(select(Plan).where(Plan.id == plan_id))
            return result.scalar_one_or_none()

    async def get_plan_by_code(self, code: str) -> Plan | None:
        async with self._session_factory() as session:
            result = await session.execute(select(Plan).where(Plan.code == code))
            return result.scalar_one_or_none()

    async def list_plans(self, *, active_only: bool = True) -> list[Plan]:
        async with self._session_factory() as session:
            stmt = select(Plan).order_by(Plan.sort_order, Plan.price_amount)
            if active_only:
                stmt = stmt.where(Plan.is_active.is_(True))
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def get_usage_by_source(self, account_id: str, source_event_id: str) -> Usage | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Usage).where(
                    Usage.account_id == account_id,
                    Usage.source_event_id == source_event_id,
                )
            )
            return result.scalar_one_or_none()

    async def list_usage(
        self, account_id: str, *, limit: int = 50, offset: int = 0
    ) -> list[Usage]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Usage)
                .where(Usage.account_id == account_id)
                .order_by(Usage.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return list(result.scalars().all())

    async def list_transactions(
        self, account_id: str, *, limit: int = 50, offset: int = 0
    ) -> list[CreditTransaction]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(CreditTransaction)
                .where(CreditTransaction.account_id == account_id)
                .order_by(CreditTransaction.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return list(result.scalars().all())

    async def summarize_by_day(
        self, account_id: str, *, start: datetime, end: datetime
    ) -> list[tuple[datetime, str, Decimal, int]]:
        """Credits per day per capability ref, for the burn chart.

        Grouped in SQL, categorised in Python: turning refs into
        browser/connector/assistant buckets is a mapping, and a mapping is
        cheaper to test outside the database than a CASE expression inside it.
        """
        async with self._session_factory() as session:
            day = func.date(Usage.created_at)
            result = await session.execute(
                select(
                    day.label("day"),
                    Usage.capability_ref,
                    func.sum(Usage.credits),
                    func.count(),
                )
                .where(
                    Usage.account_id == account_id,
                    Usage.created_at >= start,
                    Usage.created_at < end,
                )
                .group_by(day, Usage.capability_ref)
                .order_by(day)
            )
            return [
                (row[0], row[1], Decimal(row[2] or 0), int(row[3]))
                for row in result.all()
            ]

    async def summarize_by_capability(
        self, account_id: str, *, start: datetime, end: datetime
    ) -> list[tuple[str, Decimal, int]]:
        """Spend per capability — what is actually eating the plan."""
        async with self._session_factory() as session:
            total = func.sum(Usage.credits)
            result = await session.execute(
                select(Usage.capability_ref, total, func.count())
                .where(
                    Usage.account_id == account_id,
                    Usage.created_at >= start,
                    Usage.created_at < end,
                )
                .group_by(Usage.capability_ref)
                .order_by(total.desc())
            )
            return [(row[0], Decimal(row[1] or 0), int(row[2])) for row in result.all()]

    # ── writes ───────────────────────────────────────────────────────────────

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
    ) -> tuple[Usage, bool]:
        """Record consumption and debit the balance, atomically.

        Returns ``(usage, charged)``. ``charged`` is False when this event was
        already recorded — a retry returns the original row and moves no money.

        A ZERO-credit usage writes the usage row and NO transaction: free
        capabilities still belong in the usage record, but putting a no-op row
        in the wallet ledger would bury the movements that matter.
        """
        async with self._session_factory() as session, session.begin():
            account = await self._lock_account(session, account_id)

            existing = await session.execute(
                select(Usage).where(
                    Usage.account_id == account_id,
                    Usage.source_event_id == source_event_id,
                )
            )
            already = existing.scalar_one_or_none()
            if already is not None:
                return already, False

            usage = Usage(
                id=new_id("billing_usage"),
                account_id=account_id,
                subscription_id=subscription_id,
                subject_type=subject_type,
                subject_id=subject_id,
                capability_ref=capability_ref,
                credits=credits,
                unit_credits=unit_credits,
                source_event_id=source_event_id,
                metadata_json=dict(metadata),
            )
            session.add(usage)
            await session.flush()

            if credits > 0:
                from_granted, from_purchased = split_debit(credits, account.balance_granted)
                # One transaction row per bucket touched, so the two balance
                # columns are always provable from the ledger.
                for bucket, amount in (
                    (CreditBucket.granted, from_granted),
                    (CreditBucket.purchased, from_purchased),
                ):
                    if amount <= 0:
                        continue
                    txn = CreditTransaction(
                        id=new_id("credit_transaction"),
                        account_id=account_id,
                        direction=TransactionDirection.debit,
                        reason=TransactionReason.usage_charge,
                        bucket=bucket,
                        credits=amount,
                        usage_id=usage.id,
                        subscription_id=subscription_id,
                        source_event_id=source_event_id,
                    )
                    session.add(txn)
                    await session.flush()
                    account.last_transaction_id = txn.id

                account.balance_granted -= from_granted
                account.balance_purchased -= from_purchased
                account.balance = account.balance_granted + account.balance_purchased
                self._apply_block_state(account)

            return usage, True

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
    ) -> CreditTransaction | None:
        """Grant, top-up, promo, refund or correction.

        Returns ``None`` when the event was already applied — the unique
        constraints, not a lookup, are what make that safe under concurrency.
        """
        async with self._session_factory() as session:
            try:
                async with session.begin():
                    account = await self._lock_account(session, account_id)
                    txn = CreditTransaction(
                        id=new_id("credit_transaction"),
                        account_id=account_id,
                        direction=TransactionDirection.credit,
                        reason=reason,
                        bucket=bucket,
                        credits=credits,
                        subscription_id=subscription_id,
                        source_event_id=source_event_id,
                        note=note,
                    )
                    session.add(txn)
                    await session.flush()

                    if bucket == CreditBucket.granted:
                        account.balance_granted += credits
                    else:
                        account.balance_purchased += credits
                    account.balance = account.balance_granted + account.balance_purchased
                    account.last_transaction_id = txn.id
                    self._apply_block_state(account)
                    return txn
            except IntegrityError:
                # Same event replayed: a duplicate grant, top-up or expiry.
                return None

    async def expire_granted(
        self, *, account_id: str, subscription_id: str, source_event_id: str
    ) -> CreditTransaction | None:
        """Zero the granted bucket at a credit-period boundary.

        Purchased credits are untouched — money the customer paid does not
        evaporate on the 1st.
        """
        async with self._session_factory() as session:
            try:
                async with session.begin():
                    account = await self._lock_account(session, account_id)
                    expiring = account.balance_granted
                    if expiring <= 0:
                        return None
                    txn = CreditTransaction(
                        id=new_id("credit_transaction"),
                        account_id=account_id,
                        direction=TransactionDirection.debit,
                        reason=TransactionReason.expiry,
                        bucket=CreditBucket.granted,
                        credits=expiring,
                        subscription_id=subscription_id,
                        source_event_id=source_event_id,
                        note="Plan credits expired at the end of the credit period",
                    )
                    session.add(txn)
                    await session.flush()
                    account.balance_granted = Decimal("0")
                    account.balance = account.balance_purchased
                    account.last_transaction_id = txn.id
                    self._apply_block_state(account)
                    return txn
            except IntegrityError:
                return None

    async def create_subscription(
        self,
        *,
        account_id: str,
        plan_id: str,
        period_start: datetime,
        period_end: datetime,
        credit_period_start: datetime,
        credit_period_end: datetime,
        status: SubscriptionStatus = SubscriptionStatus.active,
    ) -> Subscription:
        """Put an account on a plan.

        Racing callers are resolved by the partial unique index on live
        subscriptions rather than by a check-then-insert: the loser reads back
        the winner's row, so two simultaneous first reads cannot enrol an
        account twice.
        """
        async with self._session_factory() as session:
            row = Subscription(
                id=new_id("billing_subscription"),
                account_id=account_id,
                plan_id=plan_id,
                status=status,
                period_start=period_start,
                period_end=period_end,
                credit_period_start=credit_period_start,
                credit_period_end=credit_period_end,
            )
            session.add(row)
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                result = await session.execute(
                    select(Subscription)
                    .where(
                        Subscription.account_id == account_id,
                        Subscription.status.in_(list(LIVE_SUBSCRIPTION_STATUSES)),
                    )
                    .order_by(Subscription.credit_period_end.desc())
                )
                existing = result.scalars().first()
                if existing is None:
                    raise
                return existing
            await session.refresh(row)
            return row

    async def close_and_open_period(
        self, *, subscription: Subscription, next_start: datetime, next_end: datetime
    ) -> Subscription:
        """Close the elapsed credit period and open the next one."""
        async with self._session_factory() as session, session.begin():
            current = await session.get(Subscription, subscription.id)
            if current is None:
                raise ValueError(f"Subscription {subscription.id} disappeared")
            current.status = SubscriptionStatus.expired
            nxt = Subscription(
                id=new_id("billing_subscription"),
                account_id=current.account_id,
                plan_id=current.plan_id,
                status=(
                    SubscriptionStatus.canceled
                    if current.cancel_at_period_end
                    else SubscriptionStatus.active
                ),
                period_start=current.period_start,
                period_end=current.period_end,
                credit_period_start=next_start,
                credit_period_end=next_end,
                cancel_at_period_end=current.cancel_at_period_end,
            )
            session.add(nxt)
            await session.flush()
            await session.refresh(nxt)
            return nxt

    async def set_cancel_at_period_end(
        self, subscription_id: str, *, canceled: bool
    ) -> Subscription | None:
        """Flag the period row, without touching the balance.

        Cancelling is not a refund and not an expiry: the account keeps what it
        has until the period actually ends, and the existing rollover does the
        rest.
        """
        async with self._session_factory() as session, session.begin():
            row = await session.get(Subscription, subscription_id)
            if row is None:
                return None
            row.cancel_at_period_end = canceled
            row.canceled_at = datetime.now(UTC) if canceled else None
            await session.flush()
            await session.refresh(row)
            return row

    async def mark_granted(self, subscription_id: str, when: datetime) -> None:
        async with self._session_factory() as session, session.begin():
            row = await session.get(Subscription, subscription_id)
            if row is not None:
                row.granted_at = when

    # ── internals ────────────────────────────────────────────────────────────

    async def _lock_account(self, session, account_id: str) -> CreditAccount:
        """`FOR UPDATE`, always. Two debits landing together must serialise, or
        the cached balance silently loses one of them."""
        result = await session.execute(
            select(CreditAccount)
            .where(CreditAccount.account_id == account_id)
            .with_for_update()
        )
        row = result.scalar_one_or_none()
        if row is None:
            row = CreditAccount(account_id=account_id)
            session.add(row)
            await session.flush()
        return row

    @staticmethod
    def _apply_block_state(account: CreditAccount) -> None:
        """Blocking is derived from the balance, never set by hand.

        Anything else drifts: an account topped up while blocked would stay
        blocked until someone noticed.
        """
        if account.balance <= account.block_below:
            if account.blocked_at is None:
                account.blocked_at = datetime.now(UTC)
                account.block_reason = "No credits left"
        else:
            account.blocked_at = None
            account.block_reason = None
