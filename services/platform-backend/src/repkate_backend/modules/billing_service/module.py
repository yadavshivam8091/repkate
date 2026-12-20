"""Billing service module assembly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule
from repkate_backend.core.logging import get_logger

from .event_consumer import UsageChargeConsumer
from .repository import BillingRepository
from .router import router
from .service import BillingService

if TYPE_CHECKING:
    from fastapi import FastAPI

log = get_logger(__name__)


class BillingServiceModule(BaseModule):
    name = "billing_service"

    def register(self, app: FastAPI) -> None:
        repository = BillingRepository(self._session_factory)
        # The queue and the capability-price adapter are injected by the host
        # once those are wired. Until then the service charges inline and
        # catalog capabilities price at 0 — the module stays usable rather than
        # refusing to start.
        # BaseModule receives the queue at construction (see `main.create_app`);
        # app.state is only the fallback for hosts that set it there.
        queue = getattr(self, "_queue", None) or getattr(app.state, "_queue", None)
        capability_prices = getattr(app.state, "_capability_prices", None)
        service = BillingService(repository, capability_prices, queue)
        app.state._billing_service = service
        if queue is not None:
            app.state._billing_usage_consumer = UsageChargeConsumer(service, queue)
        app.include_router(router)
        log.info(
            "billing_service_registered",
            mode="credits",
            charging="queued" if queue is not None else "inline",
            capability_prices="wired" if capability_prices is not None else "default_zero",
        )
