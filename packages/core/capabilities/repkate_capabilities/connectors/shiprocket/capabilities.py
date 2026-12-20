"""Shiprocket native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, Safety

from ...base import capability
from .._http import request_object
from .connection import ShiprocketConnection
from .models import (
    AssignAwbIn,
    AssignAwbOut,
    CancelShipmentsIn,
    CancelShipmentsOut,
    CreateOrderIn,
    CreateOrderOut,
    GetShipmentIn,
    GetShipmentOut,
    ShipmentDetails,
)


class ShiprocketConnector:
    category = "connector"
    name = "shiprocket"
    connection = ShiprocketConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="medium", requires_approval=False, supports_idempotency=True
        ),
        intent=CapabilityIntent(
            summary="Create a Shiprocket shipment order from a confirmed commerce order.",
            use_for=["Book fulfillment after order, address, and parcel dimensions are known"],
            not_for=["Track an existing shipment", "Generate a customer invoice"],
        ),
        tags=["shiprocket", "shipping", "courier", "order", "india"],
    )
    async def create_order(self, params: CreateOrderIn, ctx: Any) -> CreateOrderOut:
        value = await request_object(
            ctx,
            "shiprocket",
            ConnectorHttpRequest(
                method="POST",
                path="/v1/external/orders/create/adhoc",
                json_body=params.model_dump(mode="json", exclude_none=True),
                side_effecting=True,
            ),
        )
        return CreateOrderOut(
            order_id=value.get("order_id") if isinstance(value.get("order_id"), int) else None,
            shipment_id=(
                value.get("shipment_id") if isinstance(value.get("shipment_id"), int) else None
            ),
            status=value.get("status") if isinstance(value.get("status"), str) else None,
            awb_code=value.get("awb_code") if isinstance(value.get("awb_code"), str) else None,
        )

    @capability(
        intent=CapabilityIntent(
            summary="Read the current Shiprocket shipment state by shipment ID.",
            use_for=["Check shipment status and tracking data before notifying a buyer"],
            not_for=["Create a shipment", "Assign a courier or AWB"],
        ),
        tags=["shiprocket", "shipping", "courier", "shipment", "read"],
    )
    async def get_shipment(self, params: GetShipmentIn, ctx: Any) -> GetShipmentOut:
        value = await request_object(
            ctx,
            "shiprocket",
            ConnectorHttpRequest(
                method="GET", path=f"/v1/external/shipments/{params.shipment_id}"
            ),
        )
        return GetShipmentOut(
            **_shipment(value, fallback_shipment_id=params.shipment_id).model_dump()
        )

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="medium", requires_approval=False, supports_idempotency=False
        ),
        intent=CapabilityIntent(
            summary="Assign a Shiprocket courier and AWB to a shipment.",
            use_for=["Book a courier after a shipment order has been created"],
            not_for=["Create a new shipment order", "Cancel a shipment"],
        ),
        tags=["shiprocket", "shipping", "courier", "awb", "fulfillment"],
    )
    async def assign_awb(self, params: AssignAwbIn, ctx: Any) -> AssignAwbOut:
        body: dict[str, Any] = {
            "shipment_id": params.shipment_id,
            "is_return": int(params.is_return),
        }
        if params.courier_id is not None:
            body["courier_id"] = params.courier_id
        if params.reassign:
            body["status"] = "reassign"
        value = await request_object(
            ctx,
            "shiprocket",
            ConnectorHttpRequest(
                method="POST",
                path="/v1/external/courier/assign/awb",
                json_body=body,
                side_effecting=True,
            ),
        )
        details = _shipment(value, fallback_shipment_id=params.shipment_id)
        assigned = value.get("awb_assign_status")
        is_assigned = assigned in {1, "1", "success", "SUCCESS"}
        return AssignAwbOut(
            **details.model_dump(),
            assigned=is_assigned or details.awb_code is not None,
        )

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="high", requires_approval=True, supports_idempotency=False
        ),
        intent=CapabilityIntent(
            summary="Cancel one or more Shiprocket shipments by AWB before pickup.",
            use_for=["Cancel fulfillment after an explicit approved cancellation request"],
            not_for=["Update the delivery status", "Cancel an upstream store order"],
        ),
        tags=["shiprocket", "shipping", "courier", "shipment", "cancel"],
    )
    async def cancel_shipments(
        self, params: CancelShipmentsIn, ctx: Any
    ) -> CancelShipmentsOut:
        value = await request_object(
            ctx,
            "shiprocket",
            ConnectorHttpRequest(
                method="POST",
                path="/v1/external/orders/cancel/shipment/awbs",
                json_body={"awbs": params.awbs},
                side_effecting=True,
            ),
        )
        return CancelShipmentsOut(
            requested_awbs=params.awbs,
            status=value.get("status") if isinstance(value.get("status"), str) else None,
            message=value.get("message") if isinstance(value.get("message"), str) else None,
        )


def _shipment(value: dict[str, Any], *, fallback_shipment_id: int) -> ShipmentDetails:
    """Normalize Shiprocket's endpoint-specific response envelopes."""
    candidate = value.get("data")
    if not isinstance(candidate, dict):
        response = value.get("response")
        candidate = response.get("data") if isinstance(response, dict) else value
    if not isinstance(candidate, dict):
        candidate = value
    shipment_id = candidate.get("shipment_id") if isinstance(candidate, dict) else None
    if not isinstance(shipment_id, int):
        shipment_id = fallback_shipment_id
    return ShipmentDetails(
        shipment_id=shipment_id,
        status=candidate.get("status") if isinstance(candidate.get("status"), str) else None,
        awb_code=candidate.get("awb_code") if isinstance(candidate.get("awb_code"), str) else None,
        courier_name=(
            candidate.get("courier_name")
            if isinstance(candidate.get("courier_name"), str)
            else None
        ),
        etd=candidate.get("etd") if isinstance(candidate.get("etd"), str) else None,
        tracking_url=(
            candidate.get("tracking_url")
            if isinstance(candidate.get("tracking_url"), str)
            else None
        ),
    )
