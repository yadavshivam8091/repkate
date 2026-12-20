"""Credit balance, history and plans.

Read-only for customers. Credits move through the queue (usage) or through
ops-only routes (top-ups, corrections) — never through a route a customer can
call, or the balance becomes a suggestion.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query

from repkate_backend.modules.user_service.dependencies import (
    AccountAdmin,
    AccountOwner,
    CurrentUser,
)

from .constants import API_PREFIX, API_TAG
from .dependencies import BillingServiceDep
from .schemas import (
    BillingOverviewOut,
    CreditAccountOut,
    GateDecision,
    PlanOut,
    SubscriptionOut,
    TransactionOut,
    UsageOut,
    UsageSummaryOut,
)

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


@router.get("/overview", response_model=BillingOverviewOut)
async def get_overview(
    current_user: AccountAdmin,
    service: BillingServiceDep,
) -> BillingOverviewOut:
    """Everything the Billing screen needs: balance, plan, and what expires when."""
    return await service.overview(current_user.account_id)


@router.get("/balance", response_model=CreditAccountOut)
async def get_balance(
    current_user: CurrentUser,
    service: BillingServiceDep,
) -> CreditAccountOut:
    """Any member may see the balance — a run they start can be refused by it."""
    return await service.get_account(current_user.account_id)


@router.get("/gate", response_model=GateDecision)
async def get_gate(
    current_user: CurrentUser,
    service: BillingServiceDep,
) -> GateDecision:
    """Can new work start? The UI uses this to explain a blocked Run button
    before the user presses it."""
    return await service.can_start(current_user.account_id)


@router.get("/usage", response_model=list[UsageOut])
async def list_usage(
    current_user: AccountAdmin,
    service: BillingServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[UsageOut]:
    """What was consumed — including the free things, which is the point of
    keeping usage separate from the wallet ledger."""
    rows = await service.list_usage(current_user.account_id, limit=limit, offset=offset)
    return [UsageOut.model_validate(row) for row in rows]


@router.get("/transactions", response_model=list[TransactionOut])
async def list_transactions(
    current_user: AccountAdmin,
    service: BillingServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TransactionOut]:
    """Why the balance is what it is: grants, top-ups, charges, expiry."""
    rows = await service.list_transactions(current_user.account_id, limit=limit, offset=offset)
    return [TransactionOut.model_validate(row) for row in rows]


@router.get("/usage-summary", response_model=UsageSummaryOut)
async def get_usage_summary(
    current_user: AccountAdmin,
    service: BillingServiceDep,
    days: Annotated[int, Query(ge=1, le=180)] = 30,
) -> UsageSummaryOut:
    """Credits per day and per capability, for the burn chart and the breakdown.

    A day count rather than two timestamps: every caller wants "the last N
    days", and letting the client pick arbitrary windows invites the
    off-by-one that makes a chart disagree with the balance.
    """
    end = datetime.now(UTC)
    start = end - timedelta(days=days)
    return await service.usage_summary(current_user.account_id, start=start, end=end)


@router.get("/plans", response_model=list[PlanOut])
async def list_plans(
    current_user: CurrentUser,
    service: BillingServiceDep,
) -> list[PlanOut]:
    return [PlanOut.model_validate(plan) for plan in await service.list_plans()]


@router.post("/subscription/cancel", response_model=SubscriptionOut)
async def cancel_subscription(
    current_user: AccountOwner,
    service: BillingServiceDep,
) -> SubscriptionOut:
    """Stop the plan renewing at the end of the paid term.

    Owner-only: it decides what the account is billed. This route flips the
    ENTITLEMENT flag; the recurring mandate lives at the payment provider and
    must be cancelled through it, which is what the webhook will call this for.
    """
    return await service.set_cancellation(current_user.account_id, canceled=True)


@router.post("/subscription/resume", response_model=SubscriptionOut)
async def resume_subscription(
    current_user: AccountOwner,
    service: BillingServiceDep,
) -> SubscriptionOut:
    """Undo a cancellation, while the term is still running."""
    return await service.set_cancellation(current_user.account_id, canceled=False)
