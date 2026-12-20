"""Razorpay payment-link capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import (
    CapabilityIntent,
    ConnectorHttpRequest,
    PermanentError,
    Safety,
    TransientError,
)

from ...base import capability, verifier
from .connection import RazorpayConnection
from .models import CreatePaymentLinkIn, GetPaymentLinkIn, PaymentLinkOut


class RazorpayConnector:
    category = "connector"
    name = "razorpay"
    connection = RazorpayConnection()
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
            summary="Create a Razorpay payment link for a specific amount and reference.",
            use_for=["Collect a customer payment using a hosted Razorpay payment link"],
            not_for=["Capture a card directly", "Create an accounting invoice"],
        ),
        tags=["razorpay", "payment", "payment-link", "india"],
    )
    async def create_payment_link(self, params: CreatePaymentLinkIn, ctx: Any) -> PaymentLinkOut:
        body = params.model_dump(mode="json", exclude_none=True)
        response = await _request(
            ctx,
            ConnectorHttpRequest(
                method="POST",
                path="/v1/payment_links",
                json_body=body,
                side_effecting=True,
            ),
        )
        return _payment_link(response)

    @verifier(for_action="create_payment_link")
    async def verify_create_payment_link(
        self, params: CreatePaymentLinkIn, ctx: Any
    ) -> PaymentLinkOut:
        response = await _request(
            ctx,
            ConnectorHttpRequest(
                method="GET",
                path="/v1/payment_links",
                query={"reference_id": params.reference_id, "count": 1},
            ),
        )
        if not isinstance(response, dict) or not isinstance(response.get("payment_links"), list):
            raise TransientError("Razorpay payment link is not observable yet")
        links = response["payment_links"]
        if not links or not isinstance(links[0], dict):
            raise TransientError("Razorpay payment link is not observable yet")
        return _payment_link(links[0])

    @capability(
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Fetch one Razorpay payment link by its identifier.",
            use_for=["Check payment-link status and paid amount"],
            not_for=["Create or cancel a payment link", "Fetch arbitrary payments"],
        ),
        tags=["razorpay", "payment", "payment-link", "read"],
    )
    async def get_payment_link(self, params: GetPaymentLinkIn, ctx: Any) -> PaymentLinkOut:
        response = await _request(
            ctx,
            ConnectorHttpRequest(
                method="GET",
                path=f"/v1/payment_links/{params.payment_link_id}",
            ),
        )
        return _payment_link(response)


async def _request(ctx: Any, request: ConnectorHttpRequest) -> Any:
    if ctx.connector_http is None:
        raise RuntimeError("runtime connector HTTP client is not configured")
    response = await ctx.connector_http.request("razorpay", request, run_id=ctx.run_id)
    return response.body


def _payment_link(value: Any) -> PaymentLinkOut:
    if not isinstance(value, dict):
        raise PermanentError("Razorpay returned a non-object payment link")
    try:
        return PaymentLinkOut.model_validate(value)
    except ValueError as exc:
        raise PermanentError("Razorpay returned an invalid payment link") from exc
