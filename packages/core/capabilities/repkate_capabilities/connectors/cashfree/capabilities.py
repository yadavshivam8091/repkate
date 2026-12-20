"""Cashfree Payment Gateway native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, Safety

from ...base import capability
from .._http import request_object, required_string
from .connection import CashfreeConnection
from .models import CreateOrderIn, CreateOrderOut


class CashfreeConnector:
    category = "connector"
    name = "cashfree"
    connection = CashfreeConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write",
            risk="low",
            requires_approval=False,
            supports_idempotency=True,
        ),
        intent=CapabilityIntent(
            summary="Create a Cashfree payment order for a customer.",
            use_for=["Start a payment collection flow for a known customer and amount"],
            not_for=["Issue an accounting invoice", "Refund or capture a payment"],
        ),
        tags=["cashfree", "payment", "order", "india"],
    )
    async def create_order(self, params: CreateOrderIn, ctx: Any) -> CreateOrderOut:
        value = await request_object(
            ctx,
            "cashfree",
            ConnectorHttpRequest(
                method="POST",
                path="/orders",
                json_body=params.model_dump(mode="json", exclude_none=True),
                side_effecting=True,
            ),
        )
        return CreateOrderOut(
            cf_order_id=required_string("cashfree", value, "cf_order_id"),
            order_id=str(value.get("order_id") or params.order_id),
            payment_session_id=value.get("payment_session_id")
            if isinstance(value.get("payment_session_id"), str)
            else None,
            order_status=value.get("order_status")
            if isinstance(value.get("order_status"), str)
            else None,
        )
