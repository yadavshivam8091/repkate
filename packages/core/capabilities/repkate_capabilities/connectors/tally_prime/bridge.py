"""Runtime port for the customer-network TallyPrime bridge."""

from __future__ import annotations

from typing import Protocol

from .models import CreateSalesVoucherIn, CreateSalesVoucherOut


class TallyPrimeBridgePort(Protocol):
    """A paired private agent that owns the local TallyPrime XML connection."""

    async def create_sales_voucher(
        self, params: CreateSalesVoucherIn, *, run_id: str
    ) -> CreateSalesVoucherOut: ...
