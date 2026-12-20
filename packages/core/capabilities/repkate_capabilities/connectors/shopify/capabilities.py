"""Shopify Admin GraphQL native capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, PermanentError, Safety

from ...base import capability
from .._http import request_object
from .connection import ShopifyConnection
from .models import (
    AddOrderTagsIn,
    AddOrderTagsOut,
    CreateDraftOrderIn,
    CreateDraftOrderOut,
    GetOrderIn,
    GetOrderOut,
    ListOrdersIn,
    ListOrdersOut,
    ShopifyOrderSummary,
)

_GRAPHQL_PATH = "/admin/api/2026-07/graphql.json"


class ShopifyConnector:
    category = "connector"
    name = "shopify"
    connection = ShopifyConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="medium", requires_approval=False, supports_idempotency=True
        ),
        intent=CapabilityIntent(
            summary="Create a Shopify draft order with typed line items.",
            use_for=["Prepare an order for merchant review or invoicing"],
            not_for=["Mark an existing order fulfilled", "Read an order list"],
        ),
        tags=["shopify", "commerce", "order", "draft_order"],
    )
    async def create_draft_order(
        self, params: CreateDraftOrderIn, ctx: Any
    ) -> CreateDraftOrderOut:
        line_items: list[dict[str, Any]] = []
        for item in params.line_items:
            value: dict[str, Any] = {"quantity": item.quantity}
            if item.variant_id is not None:
                value["variantId"] = item.variant_id
            if item.title is not None:
                value["title"] = item.title
            if item.unit_price is not None:
                value["originalUnitPrice"] = item.unit_price
            line_items.append(value)
        payload = await request_object(
            ctx,
            "shopify",
            ConnectorHttpRequest(
                method="POST",
                path=_GRAPHQL_PATH,
                json_body={
                    "query": (
                        "mutation DraftOrderCreate($input: DraftOrderInput!) { "
                        "draftOrderCreate(input: $input) { "
                        "draftOrder { id name invoiceUrl } userErrors { message } } }"
                    ),
                    "variables": {
                        "input": {
                            "email": params.email,
                            "lineItems": line_items,
                            "note": params.note,
                            "tags": params.tags,
                        }
                    },
                },
                side_effecting=True,
            ),
        )
        value = _graphql_mutation(payload, "draftOrderCreate")
        draft_order = value.get("draftOrder")
        if not isinstance(draft_order, dict) or not isinstance(draft_order.get("id"), str):
            raise PermanentError("shopify draft-order response is missing draftOrder.id")
        return CreateDraftOrderOut(
            draft_order_id=draft_order["id"],
            name=draft_order.get("name") if isinstance(draft_order.get("name"), str) else None,
            invoice_url=(
                draft_order.get("invoiceUrl")
                if isinstance(draft_order.get("invoiceUrl"), str)
                else None
            ),
        )

    @capability(
        intent=CapabilityIntent(
            summary="List recent Shopify orders with a merchant-supplied query.",
            use_for=["Read order details before a downstream fulfillment workflow"],
            not_for=["Create or update an order"],
        ),
        tags=["shopify", "commerce", "order", "read"],
    )
    async def list_orders(self, params: ListOrdersIn, ctx: Any) -> ListOrdersOut:
        payload = await request_object(
            ctx,
            "shopify",
            ConnectorHttpRequest(
                method="POST",
                path=_GRAPHQL_PATH,
                json_body={
                    "query": (
                        "query Orders($first: Int!, $query: String) { "
                        "orders(first: $first, query: $query) { nodes { "
                        "id name displayFinancialStatus "
                        "currentTotalPriceSet { shopMoney { amount currencyCode } } "
                        "} } }"
                    ),
                    "variables": {"first": params.first, "query": params.query},
                },
            ),
        )
        data = _graphql_data(payload)
        orders_container = data.get("orders")
        nodes = orders_container.get("nodes") if isinstance(orders_container, dict) else None
        if not isinstance(nodes, list):
            raise PermanentError("shopify orders response is missing nodes")
        orders: list[ShopifyOrderSummary] = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            order_id = node.get("id")
            name = node.get("name")
            if not isinstance(order_id, str) or not isinstance(name, str):
                continue
            money = _shop_money(node.get("currentTotalPriceSet"))
            orders.append(
                ShopifyOrderSummary(
                    order_id=order_id,
                    name=name,
                    display_financial_status=(
                        node.get("displayFinancialStatus")
                        if isinstance(node.get("displayFinancialStatus"), str)
                        else None
                    ),
                    total_price=money.get("amount") if money is not None else None,
                    currency_code=money.get("currencyCode") if money is not None else None,
                )
            )
        return ListOrdersOut(orders=orders)

    @capability(
        intent=CapabilityIntent(
            summary="Read one Shopify order using its GraphQL global ID.",
            use_for=["Inspect an order before fulfillment, tagging, or downstream shipping"],
            not_for=["List many orders", "Create a draft order"],
        ),
        tags=["shopify", "commerce", "order", "read"],
    )
    async def get_order(self, params: GetOrderIn, ctx: Any) -> GetOrderOut:
        payload = await request_object(
            ctx,
            "shopify",
            ConnectorHttpRequest(
                method="POST",
                path=_GRAPHQL_PATH,
                json_body={
                    "query": (
                        "query Order($id: ID!) { node(id: $id) { "
                        "... on Order { id name displayFinancialStatus tags "
                        "currentTotalPriceSet { shopMoney { amount currencyCode } } "
                        "} } }"
                    ),
                    "variables": {"id": params.order_id},
                },
            ),
        )
        data = _graphql_data(payload)
        node = data.get("node")
        if not isinstance(node, dict):
            raise PermanentError("shopify order response is missing node")
        return _shopify_order(node, include_tags=True)

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="medium", requires_approval=False, supports_idempotency=True
        ),
        intent=CapabilityIntent(
            summary="Add classification tags to an existing Shopify order.",
            use_for=["Mark an order as fulfilled, reconciled, or ready for an internal workflow"],
            not_for=["Replace all order tags", "Create an order"],
        ),
        tags=["shopify", "commerce", "order", "tag", "update"],
    )
    async def add_order_tags(self, params: AddOrderTagsIn, ctx: Any) -> AddOrderTagsOut:
        payload = await request_object(
            ctx,
            "shopify",
            ConnectorHttpRequest(
                method="POST",
                path=_GRAPHQL_PATH,
                json_body={
                    "query": (
                        "mutation TagsAdd($id: ID!, $tags: [String!]!) { "
                        "tagsAdd(id: $id, tags: $tags) { node { "
                        "id ... on Order { tags } } userErrors { message } } }"
                    ),
                    "variables": {"id": params.order_id, "tags": params.tags},
                },
                side_effecting=True,
            ),
        )
        value = _graphql_mutation(payload, "tagsAdd")
        node = value.get("node")
        if not isinstance(node, dict) or not isinstance(node.get("id"), str):
            raise PermanentError("shopify tags-add response is missing node.id")
        tags = node.get("tags")
        if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
            raise PermanentError("shopify tags-add response is missing node.tags")
        return AddOrderTagsOut(order_id=node["id"], tags=tags)


def _graphql_mutation(payload: dict[str, Any], field: str) -> dict[str, Any]:
    data = _graphql_data(payload)
    value = data.get(field)
    if not isinstance(value, dict):
        raise PermanentError(f"shopify response is missing {field}")
    errors = value.get("userErrors")
    if isinstance(errors, list) and errors:
        messages = [item.get("message") for item in errors if isinstance(item, dict)]
        detail = "; ".join(message for message in messages if isinstance(message, str))
        raise PermanentError(f"shopify rejected the request: {detail or 'user error'}")
    return value


def _graphql_data(payload: dict[str, Any]) -> dict[str, Any]:
    errors = payload.get("errors")
    if isinstance(errors, list) and errors:
        raise PermanentError("shopify returned GraphQL errors")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise PermanentError("shopify response is missing GraphQL data")
    return data


def _shop_money(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    shop_money = value.get("shopMoney")
    if not isinstance(shop_money, dict):
        return None
    amount = shop_money.get("amount")
    currency = shop_money.get("currencyCode")
    if not isinstance(amount, str) or not isinstance(currency, str):
        return None
    return {"amount": amount, "currencyCode": currency}


def _shopify_order(node: dict[str, Any], *, include_tags: bool) -> GetOrderOut:
    order_id = node.get("id")
    name = node.get("name")
    if not isinstance(order_id, str) or not isinstance(name, str):
        raise PermanentError("shopify order response is missing id or name")
    money = _shop_money(node.get("currentTotalPriceSet"))
    raw_tags = node.get("tags")
    tags = [tag for tag in raw_tags if isinstance(tag, str)] if isinstance(raw_tags, list) else []
    return GetOrderOut(
        order_id=order_id,
        name=name,
        display_financial_status=(
            node.get("displayFinancialStatus")
            if isinstance(node.get("displayFinancialStatus"), str)
            else None
        ),
        total_price=money.get("amount") if money is not None else None,
        currency_code=money.get("currencyCode") if money is not None else None,
        tags=tags if include_tags else [],
    )
