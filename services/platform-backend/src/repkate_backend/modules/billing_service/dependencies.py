"""Billing service FastAPI dependency aliases."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request

if TYPE_CHECKING:
    from .service import BillingService


def get_billing_service(request: Request) -> BillingService:
    return request.app.state._billing_service  # type: ignore[no-any-return]


BillingServiceDep = Annotated["BillingService", Depends(get_billing_service)]
