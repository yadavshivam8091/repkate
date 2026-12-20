"""Credit billing service — the behaviours that decide whether money is right.

Fakes stand in for the repository, so what is under test is the SERVICE's
policy: when work is refused, when the balance may go negative, and that a
rollover expires exactly once and grants exactly once however many times it is
attempted.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

import pytest

from repkate_backend.modules.billing_service.constants import (
    REF_BROWSER_STEP,
    BillingPeriod,
    CreditBucket,
    SubjectType,
    SubscriptionStatus,
    TransactionReason,
)
from repkate_backend.modules.billing_service.exceptions import BillingValidationError
from repkate_backend.modules.billing_service.models import (
    CreditAccount,
    Plan,
    Subscription,
)
from repkate_backend.modules.billing_service.ports import BillingRepositoryPort
from repkate_backend.modules.billing_service.schemas import ChargeRequest, TopUpRequest
from repkate_backend.modules.billing_service.service import BillingService

ACCOUNT = "acct_1"


class FakeRepo:
    """In-memory stand-in that keeps the two invariants the real one enforces:
    balance == granted + purchased, and grants/expiries happen once."""

    def __init__(self, *, granted: Decimal = Decimal(0), purchased: Decimal = Decimal(0)) -> None:
        self.account = CreditAccount(
            account_id=ACCOUNT,
            balance=granted + purchased,
            balance_granted=granted,
            balance_purchased=purchased,
            block_below=Decimal(0),
            low_balance_threshold=Decimal(50),
        )
        self.plan: Plan | None = None
        # Keyed by code, for the free-plan enrolment path. Empty by default, so
        # a test that says nothing about plans still exercises the
        # prepaid-only-account case.
        self.plans_by_code: dict[str, Plan] = {}
        self.subscription: Subscription | None = None
        self.subscriptions_created = 0
        self.applied_events: set[str] = set()
        self.charges: list[tuple[str, Decimal]] = []
        self.expiries: list[str] = []
        self.grants: list[Decimal] = []
        self.periods_opened = 0

    async def get_account(self, account_id: str) -> CreditAccount:
        return self.account

    async def ensure_account(self, account_id: str) -> CreditAccount:
        return self.account

    async def get_live_subscription(self, account_id: str) -> Subscription | None:
        return self.subscription

    async def get_plan(self, plan_id: str) -> Plan | None:
        return self.plan

    async def get_plan_by_code(self, code: str) -> Plan | None:
        return self.plans_by_code.get(code)

    async def list_plans(self, *, active_only: bool = True) -> list[Plan]:
        return [self.plan] if self.plan else []

    async def create_subscription(self, **kw: Any) -> Subscription:
        self.subscriptions_created += 1
        self.subscription = Subscription(
            id=f"bsub_{self.subscriptions_created}",
            account_id=kw["account_id"],
            plan_id=kw["plan_id"],
            status=kw.get("status", SubscriptionStatus.active),
            period_start=kw["period_start"],
            period_end=kw["period_end"],
            credit_period_start=kw["credit_period_start"],
            credit_period_end=kw["credit_period_end"],
        )
        return self.subscription

    async def get_usage_by_source(self, account_id: str, source_event_id: str) -> None:
        return None

    async def list_usage(self, account_id: str, **_: Any) -> list[Any]:
        return []

    async def list_transactions(self, account_id: str, **_: Any) -> list[Any]:
        return []

    async def record_charge(self, **kw: Any) -> tuple[Any, bool]:
        key = kw["source_event_id"]
        if key in self.applied_events:
            return _usage_stub(kw), False
        self.applied_events.add(key)
        credits = kw["credits"]
        self.charges.append((kw["capability_ref"], credits))
        from_granted = min(credits, max(self.account.balance_granted, Decimal(0)))
        self.account.balance_granted -= from_granted
        self.account.balance_purchased -= credits - from_granted
        self.account.balance = self.account.balance_granted + self.account.balance_purchased
        return _usage_stub(kw), True

    async def add_credits(self, **kw: Any) -> Any:
        key = (kw["source_event_id"], kw["reason"])
        if key in self.applied_events:
            return None
        self.applied_events.add(key)  # type: ignore[arg-type]
        if kw["bucket"] == CreditBucket.granted:
            self.account.balance_granted += kw["credits"]
            self.grants.append(kw["credits"])
        else:
            self.account.balance_purchased += kw["credits"]
        self.account.balance = self.account.balance_granted + self.account.balance_purchased
        return object()

    async def expire_granted(self, **kw: Any) -> Any:
        if kw["source_event_id"] in self.applied_events:
            return None
        self.applied_events.add(kw["source_event_id"])
        self.expiries.append(kw["subscription_id"])
        self.account.balance_granted = Decimal(0)
        self.account.balance = self.account.balance_purchased
        return object()

    async def close_and_open_period(
        self, *, subscription: Subscription, next_start: datetime, next_end: datetime
    ) -> Subscription:
        self.periods_opened += 1
        self.subscription = _subscription(
            sub_id=f"sub_{self.periods_opened + 1}",
            plan_id=subscription.plan_id,
            start=next_start,
            end=next_end,
        )
        return self.subscription

    async def set_cancel_at_period_end(
        self, subscription_id: str, *, canceled: bool
    ) -> Subscription | None:
        if self.subscription is None:
            return None
        self.subscription.cancel_at_period_end = canceled
        self.subscription.canceled_at = datetime.now(UTC) if canceled else None
        return self.subscription

    async def mark_granted(self, subscription_id: str, when: datetime) -> None:
        if self.subscription is not None:
            self.subscription.granted_at = when


def _usage_stub(kw: dict[str, Any]) -> Any:
    class _U:
        id = "buse_1"
        credits = kw["credits"]

    return _U()


def _subscription(*, sub_id: str, plan_id: str, start: datetime, end: datetime) -> Subscription:
    return Subscription(
        id=sub_id,
        account_id=ACCOUNT,
        plan_id=plan_id,
        status=SubscriptionStatus.active,
        period_start=start,
        period_end=end,
        credit_period_start=start,
        credit_period_end=end,
    )


def _plan(credits: Decimal = Decimal(100)) -> Plan:
    return Plan(
        id="plan_1",
        code="growth",
        name="Growth",
        description="",
        credits_included=credits,
        credit_grant_period=BillingPeriod.monthly,
        billing_period=BillingPeriod.monthly,
        price_amount=Decimal(0),
        currency="INR",
        platform_prices_json={},
        entitlements_json=[],
    )


def _service(repo: FakeRepo) -> BillingService:
    return BillingService(cast(BillingRepositoryPort, repo))


@pytest.mark.asyncio
async def test_gate_allows_while_in_credit_and_refuses_at_the_floor() -> None:
    repo = FakeRepo(purchased=Decimal(10))
    service = _service(repo)
    assert (await service.can_start(ACCOUNT)).allowed

    repo.account.balance = Decimal(0)
    decision = await service.can_start(ACCOUNT)
    assert not decision.allowed
    assert decision.reason


@pytest.mark.asyncio
async def test_gate_warns_before_it_refuses() -> None:
    """A customer should learn they are nearly out before a run is blocked."""
    repo = FakeRepo(purchased=Decimal(10))
    decision = await _service(repo).can_start(ACCOUNT)
    assert decision.allowed and decision.low_balance


@pytest.mark.asyncio
async def test_work_already_done_is_charged_even_into_the_negative() -> None:
    """The gate stops NEW work; it never refuses to record work that happened.
    A run that already sent an email must not lose its charge."""
    repo = FakeRepo(purchased=Decimal(2))
    result = await _service(repo).charge(
        ChargeRequest(
            account_id=ACCOUNT,
            subject_type=SubjectType.workflow_run,
            subject_id="run_1",
            capability_ref=REF_BROWSER_STEP,
            source_event_id="run_1:step_3",
        )
    )
    assert result.charged
    assert repo.account.balance < 0, "an overdraft is allowed, not an error"


@pytest.mark.asyncio
async def test_a_retried_step_is_charged_once() -> None:
    """Three attempts of one step share one derived source_event_id."""
    repo = FakeRepo(purchased=Decimal(100))
    service = _service(repo)
    request = ChargeRequest(
        account_id=ACCOUNT,
        subject_type=SubjectType.workflow_run,
        subject_id="run_1",
        capability_ref=REF_BROWSER_STEP,
        source_event_id="run_1:step_3",
    )
    first = await service.charge(request)
    second = await service.charge(request)
    third = await service.charge(request)

    assert first.charged
    assert not second.charged and not third.charged
    assert len(repo.charges) == 1
    assert repo.account.balance == Decimal(100) - first.credits


@pytest.mark.asyncio
async def test_top_up_clears_an_overdraft_first() -> None:
    repo = FakeRepo(purchased=Decimal(-15))
    account = await _service(repo).top_up(
        TopUpRequest(account_id=ACCOUNT, credits=Decimal(50), source_event_id="pay_1")
    )
    assert account.balance == Decimal(35)


@pytest.mark.asyncio
async def test_rollover_expires_granted_keeps_purchased_and_regrants() -> None:
    now = datetime.now(UTC)
    repo = FakeRepo(granted=Decimal(40), purchased=Decimal(25))
    repo.plan = _plan(Decimal(100))
    repo.subscription = _subscription(
        sub_id="sub_1",
        plan_id="plan_1",
        start=now - timedelta(days=31),
        end=now - timedelta(minutes=1),
    )
    repo.subscription.granted_at = now - timedelta(days=31)

    account = await _service(repo).get_account(ACCOUNT)

    assert repo.expiries == ["sub_1"], "the elapsed period's allowance expires"
    assert repo.grants == [Decimal(100)], "the new period grants once"
    # 25 purchased survived; 40 granted did not; 100 newly granted.
    assert account.balance == Decimal(125)
    assert account.balance_purchased == Decimal(25)


@pytest.mark.asyncio
async def test_rollover_is_idempotent_under_repeated_reads() -> None:
    """Lazy rollover means concurrent reads all see an elapsed period. Only one
    may expire and only one may grant."""
    now = datetime.now(UTC)
    repo = FakeRepo(granted=Decimal(40))
    repo.plan = _plan(Decimal(100))
    repo.subscription = _subscription(
        sub_id="sub_1",
        plan_id="plan_1",
        start=now - timedelta(days=31),
        end=now - timedelta(minutes=1),
    )
    repo.subscription.granted_at = now - timedelta(days=31)
    service = _service(repo)

    await service.get_account(ACCOUNT)
    await service.get_account(ACCOUNT)
    await service.get_account(ACCOUNT)

    assert repo.expiries == ["sub_1"]
    assert repo.grants == [Decimal(100)]


@pytest.mark.asyncio
async def test_charge_is_queued_when_a_queue_exists() -> None:
    """The engine's path must not touch the database."""

    class FakeQueue:
        def __init__(self) -> None:
            self.published: list[tuple[str, str]] = []

        async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
            self.published.append((stream, idempotency_key))
            return "msg_1"

    repo = FakeRepo(purchased=Decimal(100))
    queue = FakeQueue()
    service = BillingService(cast(BillingRepositoryPort, repo), None, queue)

    queued = await service.enqueue_charge(
        ChargeRequest(
            account_id=ACCOUNT,
            subject_type=SubjectType.workflow_run,
            subject_id="run_1",
            capability_ref=REF_BROWSER_STEP,
            source_event_id="run_1:step_3",
        )
    )

    assert queued
    assert queue.published == [("billing:usage", "usage:acct_1:run_1:step_3")]
    assert repo.charges == [], "publishing must not write to the database"


@pytest.mark.asyncio
async def test_without_a_queue_the_caller_is_told_to_charge_inline() -> None:
    repo = FakeRepo()
    assert not await _service(repo).enqueue_charge(
        ChargeRequest(
            account_id=ACCOUNT,
            subject_type=SubjectType.workflow_run,
            capability_ref=REF_BROWSER_STEP,
            source_event_id="run_1:step_1",
        )
    )


@pytest.mark.asyncio
async def test_grant_reason_and_bucket_are_the_expiring_ones() -> None:
    now = datetime.now(UTC)
    repo = FakeRepo()
    repo.plan = _plan(Decimal(30))
    repo.subscription = _subscription(
        sub_id="sub_1",
        plan_id="plan_1",
        start=now - timedelta(days=1),
        end=now + timedelta(days=29),
    )

    await _service(repo).get_account(ACCOUNT)

    assert repo.account.balance_granted == Decimal(30)
    assert repo.account.balance_purchased == Decimal(0)
    assert ("sub_1:plan_grant", TransactionReason.plan_grant) in repo.applied_events


@pytest.mark.asyncio
async def test_an_account_with_no_plan_is_enrolled_on_free_and_granted_once() -> None:
    """Nobody is planless: the first read enrols and grants, the second does not
    grant again."""
    repo = FakeRepo()
    free = _plan(Decimal(500))
    free.id = "plan_free"
    free.code = "free"
    free.name = "Free"
    repo.plans_by_code = {"free": free}
    repo.plan = free

    account = await _service(repo).get_account(ACCOUNT)

    assert repo.subscriptions_created == 1
    assert repo.subscription is not None
    assert repo.subscription.plan_id == "plan_free"
    assert account.balance == Decimal(500)
    assert repo.grants == [Decimal(500)]

    await _service(repo).get_account(ACCOUNT)
    assert repo.subscriptions_created == 1
    assert repo.grants == [Decimal(500)]


@pytest.mark.asyncio
async def test_no_free_plan_published_leaves_the_account_prepaid_only() -> None:
    """A deployment that has not seeded plans must still read a balance."""
    repo = FakeRepo(purchased=Decimal(30))

    account = await _service(repo).get_account(ACCOUNT)

    assert repo.subscriptions_created == 0
    assert account.balance == Decimal(30)


@pytest.mark.asyncio
async def test_cancelling_flags_the_period_and_moves_no_credits() -> None:
    """Cancellation is not a refund: the allowance stays until the period ends."""
    repo = FakeRepo(granted=Decimal(100))
    plan = _plan()
    plan.price_amount = Decimal(2999)
    repo.plan = plan
    now = datetime.now(UTC)
    repo.subscription = _subscription(
        sub_id="bsub_1", plan_id=plan.id, start=now, end=now + timedelta(days=20)
    )

    out = await _service(repo).set_cancellation(ACCOUNT, canceled=True)

    assert out.cancel_at_period_end is True
    assert repo.account.balance == Decimal(100)
    assert repo.expiries == []

    resumed = await _service(repo).set_cancellation(ACCOUNT, canceled=False)
    assert resumed.cancel_at_period_end is False


@pytest.mark.asyncio
async def test_the_free_plan_has_nothing_to_cancel() -> None:
    repo = FakeRepo()
    free = _plan(Decimal(500))
    free.code = "free"
    free.price_amount = Decimal(0)
    repo.plan = free
    now = datetime.now(UTC)
    repo.subscription = _subscription(
        sub_id="bsub_1", plan_id=free.id, start=now, end=now + timedelta(days=20)
    )

    with pytest.raises(BillingValidationError):
        await _service(repo).set_cancellation(ACCOUNT, canceled=True)
