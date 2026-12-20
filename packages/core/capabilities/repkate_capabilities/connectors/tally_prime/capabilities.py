"""TallyPrime capabilities delegated to a paired private bridge."""

from __future__ import annotations

from typing import Any, cast

from repkate_contracts import CapabilityIntent, ExecutorNotAvailable, Safety

from ...base import capability
from .bridge import TallyPrimeBridgePort
from .models import CreateSalesVoucherIn, CreateSalesVoucherOut


class TallyPrimeConnector:
    category = "connector"
    name = "tally_prime"
    connection = "platform"
    runner = "native"

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="high", requires_approval=True, supports_idempotency=True
        ),
        intent=CapabilityIntent(
            summary=(
                "Create a balanced TallyPrime sales voucher through the customer's paired bridge."
            ),
            use_for=["Post an approved invoice or sale to the configured Tally company"],
            not_for=["Directly reach a customer LAN address", "Alter an existing voucher"],
        ),
        tags=["tally", "tally_prime", "accounting", "voucher", "india"],
    )
    async def create_sales_voucher(
        self, params: CreateSalesVoucherIn, ctx: Any
    ) -> CreateSalesVoucherOut:
        bridge = getattr(ctx, "tally_prime", None)
        if bridge is None:
            raise ExecutorNotAvailable("TallyPrime private bridge is not configured")
        return await cast(TallyPrimeBridgePort, bridge).create_sales_voucher(
            params, run_id=ctx.run_id
        )
