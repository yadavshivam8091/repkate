"""WooCommerce native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, PermanentError, Safety

from ...base import capability
from .._http import request_list, request_object
from .connection import WooCommerceConnection
from .models import (
    CreateOrderIn,
    CreateOrderOut,
    GetOrderIn,
    GetOrderOut,
    ListOrdersIn,
    ListOrdersOut,
    UpdateOrderStatusIn,
    UpdateOrderStatusOut,
    WooCommerceOrder,
)


class WooCommerceConnector:
    category = "connector"
    name = "woocommerce"
    connection = WooCommerceConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="medium", requires_approval=False, supports_idempotency=True
        ),
        intent=CapabilityIntent(
            summary="Create a WooCommerce order from known customer and product data.",
            use_for=["Create a store order after upstream validation"],
            not_for=["Reserve courier capacity", "Create a Shopify order"],
        ),
        tags=["woocommerce", "commerce", "order"],
    )
    async def create_order(self, params: CreateOrderIn, ctx: Any) -> CreateOrderOut:
        payload: dict[str, Any] = {
            "line_items": [
                item.model_dump(mode="json", exclude_none=True) for item in params.line_items
            ],
            "set_paid": params.set_paid,
        }
        for name in ("customer_id", "payment_method", "payment_method_title", "customer_note"):
            value = getattr(params, name)
            if value is not None:
                payload[name] = value
        if params.billing is not None:
            payload["billing"] = params.billing.model_dump(mode="json", exclude_none=True)
        if params.shipping is not None:
            payload["shipping"] = params.shipping.model_dump(mode="json", exclude_none=True)
        value = await request_object(
            ctx,
            "woocommerce",
            ConnectorHttpRequest(
                method="POST",
                path="/wp-json/wc/v3/orders",
                json_body=payload,
                side_effecting=True,
            ),
        )
        order_id = value.get("id")
        number = value.get("number")
        status = value.get("status")
        if (
            not isinstance(order_id, int)
            or not isinstance(number, str)
            or not isinstance(status, str)
        ):
            raise PermanentError("woocommerce create-order response is incomplete")
        return CreateOrderOut(
            order_id=order_id,
            number=number,
            status=status,
            total=value.get("total") if isinstance(value.get("total"), str) else None,
            currency=value.get("currency") if isinstance(value.get("currency"), str) else None,
        )

    @capability(
        intent=CapabilityIntent(
            summary="Read one WooCommerce order by ID.",
            use_for=["Inspect an order before updating fulfillment or sending it to a courier"],
            not_for=["List a filtered set of orders", "Create a new order"],
        ),
        tags=["woocommerce", "commerce", "order", "read"],
    )
    async def get_order(self, params: GetOrderIn, ctx: Any) -> GetOrderOut:
        value = await request_object(
            ctx,
            "woocommerce",
            ConnectorHttpRequest(method="GET", path=f"/wp-json/wc/v3/orders/{params.order_id}"),
        )
        return GetOrderOut(**_order(value).model_dump())

    @capability(
        intent=CapabilityIntent(
            summary="List WooCommerce orders with an optional status and date window.",
            use_for=["Find new store orders for fulfillment or reconciliation"],
            not_for=["Read the full detail for one known order", "Update order status"],
        ),
        tags=["woocommerce", "commerce", "order", "list", "read"],
    )
    async def list_orders(self, params: ListOrdersIn, ctx: Any) -> ListOrdersOut:
        query: dict[str, str | int | float | bool | list[str]] = {
            "per_page": params.per_page,
            "page": params.page,
        }
        if params.status is not None:
            query["status"] = params.status
        if params.after is not None:
            query["after"] = params.after
        if params.before is not None:
            query["before"] = params.before
        response = await request_list(
            ctx,
            "woocommerce",
            ConnectorHttpRequest(
                method="GET", path="/wp-json/wc/v3/orders", query=query
            ),
        )
        return ListOrdersOut(
            orders=[_order(item) for item in response if isinstance(item, dict)]
        )

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="medium", requires_approval=False, supports_idempotency=True
        ),
        intent=CapabilityIntent(
            summary="Set the lifecycle status of an existing WooCommerce order.",
            use_for=["Mark a confirmed order as processing or completed after fulfillment"],
            not_for=["Create a new order", "Issue a refund payment"],
        ),
        tags=["woocommerce", "commerce", "order", "status", "update"],
    )
    async def update_order_status(
        self, params: UpdateOrderStatusIn, ctx: Any
    ) -> UpdateOrderStatusOut:
        value = await request_object(
            ctx,
            "woocommerce",
            ConnectorHttpRequest(
                method="PUT",
                path=f"/wp-json/wc/v3/orders/{params.order_id}",
                json_body={"status": params.status},
                side_effecting=True,
            ),
        )
        return UpdateOrderStatusOut(**_order(value).model_dump())


def _order(value: dict[str, Any]) -> WooCommerceOrder:
    order_id = value.get("id")
    number = value.get("number")
    status = value.get("status")
    if not isinstance(order_id, int) or not isinstance(number, str) or not isinstance(status, str):
        raise PermanentError("woocommerce order response is incomplete")
    customer_id = value.get("customer_id")
    return WooCommerceOrder(
        order_id=order_id,
        number=number,
        status=status,
        total=value.get("total") if isinstance(value.get("total"), str) else None,
        currency=value.get("currency") if isinstance(value.get("currency"), str) else None,
        date_created=(
            value.get("date_created") if isinstance(value.get("date_created"), str) else None
        ),
        customer_id=customer_id if isinstance(customer_id, int) else None,
    )
