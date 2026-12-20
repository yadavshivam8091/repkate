"""Publish the plan catalog, and put accounts on a plan.

Two jobs, both idempotent:

1. **Upsert the plans.** ``PLANS`` below is the catalog. Re-running rewrites the
   same rows, so editing a price here and re-running is the way to change one.

2. **Enrol accounts.** Every account is on a plan — an account with no
   subscription is enrolled on ``free`` by the service on first read, and this
   script does the same thing in bulk for accounts that predate billing.

Prices are INR and **exclusive of 18% GST**, which is what Indian B2B buyers
expect to see (they reclaim the GST, so a tax-inclusive headline reads as more
expensive than it is). Credit counts are set against real step prices — a
browser step is 8 credits and run admission is 1, so a six-step browser run is
~49 credits, which is the number the "runs per month" comments below use.

Usage:
    uv run python scripts/seed_billing_plans.py                        # plans only
    uv run python scripts/seed_billing_plans.py --enrol-missing        # free plan for the planless
    uv run python scripts/seed_billing_plans.py --account acct_X --plan growth
    uv run python scripts/seed_billing_plans.py --list-accounts
"""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select, text

from repkate_backend.common.ids import new_id
from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory
from repkate_backend.modules.billing_service.constants import (
    BillingPeriod,
    SubscriptionStatus,
)
from repkate_backend.modules.billing_service.models import Plan, Subscription
from repkate_backend.modules.billing_service.repository import BillingRepository
from repkate_backend.modules.billing_service.service import BillingService


@dataclass(frozen=True)
class PlanSpec:
    code: str
    name: str
    description: str
    credits: str
    price: str
    billing_period: BillingPeriod
    grant_period: BillingPeriod
    entitlements: list[str]
    sort_order: int


# The ladder. ₹999 / ₹2,999 / ₹9,999 is the price ramp Indian SMB buyers already
# read fluently, and keeping the entry tier under ₹1,000 keeps it inside what
# someone will put on a card or a UPI mandate without involving procurement.
PLANS: list[PlanSpec] = [
    PlanSpec(
        code="free",
        name="Free",
        description="Try every capability. 500 credits a month, about a dozen browser runs.",
        credits="500",
        price="0",
        billing_period=BillingPeriod.monthly,
        grant_period=BillingPeriod.monthly,
        entitlements=["seats:1", "workflows:3", "support:community"],
        sort_order=0,
    ),
    PlanSpec(
        code="starter",
        name="Starter",
        description="For one person automating a handful of recurring jobs.",
        credits="5000",  # ~125 browser runs a month
        price="999",
        billing_period=BillingPeriod.monthly,
        grant_period=BillingPeriod.monthly,
        entitlements=["seats:3", "workflows:15", "support:email"],
        sort_order=10,
    ),
    PlanSpec(
        # Annual: pay for ten months, use twelve. Charged once, but credits still
        # arrive MONTHLY — the two-window design on the subscription row exists
        # for exactly this, so nobody receives a year of credits and burns them
        # in week two.
        code="starter_annual",
        name="Starter (annual)",
        description="Starter, billed yearly. Two months free; credits still arrive monthly.",
        credits="5000",
        price="9990",
        billing_period=BillingPeriod.annual,
        grant_period=BillingPeriod.monthly,
        entitlements=["seats:3", "workflows:15", "support:email"],
        sort_order=10,
    ),
    PlanSpec(
        code="growth",
        name="Growth",
        description="For a team running compliance and back-office work every day.",
        credits="20000",  # ~500 browser runs a month
        price="2999",
        billing_period=BillingPeriod.monthly,
        grant_period=BillingPeriod.monthly,
        entitlements=[
            "seats:10",
            "workflows:unlimited",
            "assistant:whatsapp",
            "support:priority",
        ],
        sort_order=20,
    ),
    PlanSpec(
        code="growth_annual",
        name="Growth (annual)",
        description="Growth, billed yearly. Two months free; credits still arrive monthly.",
        credits="20000",
        price="29990",
        billing_period=BillingPeriod.annual,
        grant_period=BillingPeriod.monthly,
        entitlements=[
            "seats:10",
            "workflows:unlimited",
            "assistant:whatsapp",
            "support:priority",
        ],
        sort_order=20,
    ),
    PlanSpec(
        code="scale",
        name="Scale",
        description="High-volume automation with a named contact and an uptime commitment.",
        credits="75000",  # ~1,875 browser runs a month
        price="9999",
        billing_period=BillingPeriod.monthly,
        grant_period=BillingPeriod.monthly,
        entitlements=[
            "seats:unlimited",
            "workflows:unlimited",
            "assistant:whatsapp",
            "support:dedicated",
            "sla:99.9",
        ],
        sort_order=30,
    ),
    PlanSpec(
        code="scale_annual",
        name="Scale (annual)",
        description="Scale, billed yearly. Two months free; credits still arrive monthly.",
        credits="75000",
        price="99990",
        billing_period=BillingPeriod.annual,
        grant_period=BillingPeriod.monthly,
        entitlements=[
            "seats:unlimited",
            "workflows:unlimited",
            "assistant:whatsapp",
            "support:dedicated",
            "sla:99.9",
        ],
        sort_order=30,
    ),
]


async def upsert_plans(session_factory) -> None:
    async with session_factory() as session, session.begin():
        existing = {
            row.code: row for row in (await session.execute(select(Plan))).scalars().all()
        }
        for spec in PLANS:
            row = existing.get(spec.code)
            if row is None:
                row = Plan(id=new_id("plan"), code=spec.code)
                session.add(row)
            row.name = spec.name
            row.description = spec.description
            row.credits_included = Decimal(spec.credits)
            row.credit_grant_period = spec.grant_period
            row.billing_period = spec.billing_period
            row.price_amount = Decimal(spec.price)
            row.currency = "INR"
            # Empty: platform work falls back to DEFAULT_PLATFORM_PRICES. A plan
            # that wants cheaper browser steps overrides them here.
            row.platform_prices_json = {}
            row.entitlements_json = list(spec.entitlements)
            row.carry_over_topups = True
            row.is_active = True
            row.sort_order = spec.sort_order
            verb = "updated" if spec.code in existing else "created"
            print(f"  {verb:<8} {spec.code:<14} ₹{spec.price:>6} · {spec.credits:>6} credits")


async def enrol(session_factory, account_id: str, plan_code: str) -> None:
    """Move one account onto a plan, retiring whatever it is on now."""
    repo = BillingRepository(session_factory)
    plan = await repo.get_plan_by_code(plan_code)
    if plan is None:
        raise SystemExit(f"No plan with code {plan_code!r}")

    retired: list[str] = []
    async with session_factory() as session, session.begin():
        live = (
            await session.execute(
                select(Subscription).where(
                    Subscription.account_id == account_id,
                    Subscription.status.in_(
                        [SubscriptionStatus.trialing, SubscriptionStatus.active]
                    ),
                )
            )
        ).scalars().all()
        for row in live:
            if row.plan_id == plan.id:
                print(f"  {account_id} already on {plan_code}")
                return
            row.status = SubscriptionStatus.expired
            row.canceled_at = datetime.now(UTC)
            retired.append(row.id)
            print(f"  {account_id} retired {row.id}")

    # The old plan's allowance goes with the old plan — granted credits belong to
    # the subscription that granted them, and nothing else would ever expire them
    # once its period row is retired. Proration on a paid upgrade is a product
    # decision, not this script's.
    for subscription_id in retired:
        await repo.expire_granted(
            account_id=account_id,
            subscription_id=subscription_id,
            source_event_id=f"{subscription_id}:expiry",
        )

    now = datetime.now(UTC)
    from repkate_backend.modules.billing_service.service import _advance

    subscription = await repo.create_subscription(
        account_id=account_id,
        plan_id=plan.id,
        period_start=now,
        period_end=_advance(now, plan.billing_period),
        credit_period_start=now,
        credit_period_end=_advance(now, plan.credit_grant_period),
    )
    # Read the overview through the service so the grant lands the same way it
    # does in production — a real plan_grant row, not a hand-written balance.
    service = BillingService(repo)
    overview = await service.overview(account_id)
    print(
        f"  {account_id} → {plan_code} ({subscription.id}) · "
        f"balance {overview.account.balance} · granted {overview.account.balance_granted}"
    )


async def enrol_missing(session_factory, plan_code: str) -> None:
    async with session_factory() as session:
        rows = (
            await session.execute(
                text(
                    "select a.id from account a"
                    " left join billing_subscription s"
                    "   on s.account_id = a.id and s.status in ('trialing','active')"
                    " where s.id is null and a.deleted_at is null"
                )
            )
        ).fetchall()
    if not rows:
        print("  every account already has a live subscription")
        return
    for (account_id,) in rows:
        await enrol(session_factory, account_id, plan_code)


async def list_accounts(session_factory) -> None:
    async with session_factory() as session:
        rows = (
            await session.execute(
                text(
                    "select a.id, a.created_at, p.code, ca.balance"
                    " from account a"
                    " left join billing_subscription s"
                    "   on s.account_id = a.id and s.status in ('trialing','active')"
                    " left join billing_plan p on p.id = s.plan_id"
                    " left join billing_credit_account ca on ca.account_id = a.id"
                    " order by a.created_at"
                )
            )
        ).fetchall()
    for account_id, created, code, balance in rows:
        bal = balance if balance is not None else "—"
        print(f"  {account_id}  {created:%Y-%m-%d}  plan={code or '—'}  balance={bal}")


async def main(args: argparse.Namespace) -> None:
    settings = get_settings()
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        if args.list_accounts:
            await list_accounts(session_factory)
            return
        print("Plans:")
        await upsert_plans(session_factory)
        if args.account:
            print(f"\nEnrolling {args.account}:")
            await enrol(session_factory, args.account, args.plan)
        if args.enrol_missing:
            print(f"\nEnrolling planless accounts on {args.plan_missing}:")
            await enrol_missing(session_factory, args.plan_missing)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed billing plans and subscriptions")
    parser.add_argument("--account", help="account id to put on a plan")
    parser.add_argument("--plan", default="growth", help="plan code for --account")
    parser.add_argument(
        "--enrol-missing",
        action="store_true",
        help="enrol every account with no live subscription",
    )
    parser.add_argument("--plan-missing", default="free", help="plan code for --enrol-missing")
    parser.add_argument("--list-accounts", action="store_true", help="show accounts and their plan")
    asyncio.run(main(parser.parse_args()))
