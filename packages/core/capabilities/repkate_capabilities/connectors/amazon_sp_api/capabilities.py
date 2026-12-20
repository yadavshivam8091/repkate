"""Amazon Selling Partner API native HTTP capabilities."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, PermanentError, Safety

from ...base import capability
from .._http import request_object
from .connection import AmazonSpApiConnection
from .models import (
    AmazonOrderSummary,
    CreateReportIn,
    CreateReportOut,
    GetOrderIn,
    GetOrderOut,
    GetReportIn,
    GetReportOut,
    ListOrdersIn,
    ListOrdersOut,
)


class AmazonSpApiConnector:
    category = "connector"
    name = "amazon_sp_api"
    connection = AmazonSpApiConnection()
    runner = "native"

    @capability(
        intent=CapabilityIntent(
            summary="List Amazon seller orders for explicit marketplaces and dates.",
            use_for=["Fetch marketplace orders before accounting or fulfillment processing"],
            not_for=["Create a listing", "Access restricted buyer PII"],
        ),
        tags=["amazon", "sp_api", "commerce", "order", "marketplace"],
    )
    async def list_orders(self, params: ListOrdersIn, ctx: Any) -> ListOrdersOut:
        query: dict[str, str | int | float | bool | list[str]] = {
            "MarketplaceIds": params.marketplace_ids,
            "CreatedAfter": params.created_after,
            "MaxResultsPerPage": params.max_results_per_page,
        }
        if params.created_before is not None:
            query["CreatedBefore"] = params.created_before
        value = await request_object(
            ctx,
            "amazon_sp_api",
            ConnectorHttpRequest(method="GET", path="/orders/v0/orders", query=query),
        )
        payload = _payload(value)
        raw_orders = payload.get("Orders")
        if not isinstance(raw_orders, list):
            raise PermanentError("amazon SP-API response is missing Orders")
        orders: list[AmazonOrderSummary] = []
        for item in raw_orders:
            if not isinstance(item, dict):
                continue
            order_id = item.get("AmazonOrderId")
            if not isinstance(order_id, str):
                continue
            total = item.get("OrderTotal")
            amount = total.get("Amount") if isinstance(total, dict) else None
            currency = total.get("CurrencyCode") if isinstance(total, dict) else None
            order_status = item.get("OrderStatus")
            purchase_date = item.get("PurchaseDate")
            orders.append(
                AmazonOrderSummary(
                    amazon_order_id=order_id,
                    order_status=order_status if isinstance(order_status, str) else None,
                    purchase_date=purchase_date if isinstance(purchase_date, str) else None,
                    order_total_amount=amount if isinstance(amount, str) else None,
                    order_total_currency=currency if isinstance(currency, str) else None,
                )
            )
        next_token = payload.get("NextToken")
        return ListOrdersOut(
            orders=orders,
            next_token=next_token if isinstance(next_token, str) else None,
        )

    @capability(
        intent=CapabilityIntent(
            summary="Read one Amazon seller order by its Amazon order ID.",
            use_for=["Inspect a marketplace order before fulfillment or reconciliation"],
            not_for=["List orders over a date range", "Access restricted buyer PII"],
        ),
        tags=["amazon", "sp_api", "commerce", "order", "read"],
    )
    async def get_order(self, params: GetOrderIn, ctx: Any) -> GetOrderOut:
        value = await request_object(
            ctx,
            "amazon_sp_api",
            ConnectorHttpRequest(
                method="GET", path=f"/orders/v0/orders/{quote(params.amazon_order_id, safe='')}"
            ),
        )
        payload = _payload(value)
        return _amazon_order(payload)

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="low", requires_approval=False, supports_idempotency=False
        ),
        intent=CapabilityIntent(
            summary="Request an on-demand Amazon Selling Partner report.",
            use_for=["Start a payout, settlement, inventory, or order report workflow"],
            not_for=["Fetch report document contents", "Create an Amazon listing"],
        ),
        tags=["amazon", "sp_api", "report", "settlement", "payout"],
    )
    async def create_report(self, params: CreateReportIn, ctx: Any) -> CreateReportOut:
        body: dict[str, Any] = {
            "reportType": params.report_type,
            "marketplaceIds": params.marketplace_ids,
        }
        if params.data_start_time is not None:
            body["dataStartTime"] = params.data_start_time
        if params.data_end_time is not None:
            body["dataEndTime"] = params.data_end_time
        if params.report_options is not None:
            body["reportOptions"] = params.report_options
        value = await request_object(
            ctx,
            "amazon_sp_api",
            ConnectorHttpRequest(
                method="POST",
                path="/reports/2021-06-30/reports",
                json_body=body,
                side_effecting=True,
            ),
        )
        report_id = value.get("reportId")
        if not isinstance(report_id, str):
            raise PermanentError("amazon SP-API create-report response is missing reportId")
        return CreateReportOut(report_id=report_id)

    @capability(
        intent=CapabilityIntent(
            summary="Poll the processing state of an Amazon report request.",
            use_for=["Wait until an Amazon report produces a report document ID"],
            not_for=["Download report document contents", "Request a new report"],
        ),
        tags=["amazon", "sp_api", "report", "poll", "read"],
    )
    async def get_report(self, params: GetReportIn, ctx: Any) -> GetReportOut:
        value = await request_object(
            ctx,
            "amazon_sp_api",
            ConnectorHttpRequest(
                method="GET",
                path=f"/reports/2021-06-30/reports/{quote(params.report_id, safe='')}",
            ),
        )
        payload = _report(value)
        report_id = payload.get("reportId")
        if not isinstance(report_id, str):
            raise PermanentError("amazon SP-API report response is missing reportId")
        return GetReportOut(
            report_id=report_id,
            report_type=(
                payload.get("reportType") if isinstance(payload.get("reportType"), str) else None
            ),
            processing_status=(
                payload.get("processingStatus")
                if isinstance(payload.get("processingStatus"), str)
                else None
            ),
            report_document_id=(
                payload.get("reportDocumentId")
                if isinstance(payload.get("reportDocumentId"), str)
                else None
            ),
            created_time=(
                payload.get("createdTime") if isinstance(payload.get("createdTime"), str) else None
            ),
            data_start_time=(
                payload.get("dataStartTime")
                if isinstance(payload.get("dataStartTime"), str)
                else None
            ),
            data_end_time=(
                payload.get("dataEndTime")
                if isinstance(payload.get("dataEndTime"), str)
                else None
            ),
        )


def _payload(value: dict[str, Any]) -> dict[str, Any]:
    payload = value.get("payload")
    if not isinstance(payload, dict):
        raise PermanentError("amazon SP-API response is missing payload")
    return payload


def _report(value: dict[str, Any]) -> dict[str, Any]:
    """Reports API responds directly, unlike the legacy Orders API envelope."""
    if isinstance(value.get("reportId"), str):
        return value
    return _payload(value)


def _amazon_order(value: dict[str, Any]) -> GetOrderOut:
    order_id = value.get("AmazonOrderId")
    if not isinstance(order_id, str):
        raise PermanentError("amazon SP-API order response is missing AmazonOrderId")
    total = value.get("OrderTotal")
    amount = total.get("Amount") if isinstance(total, dict) else None
    currency = total.get("CurrencyCode") if isinstance(total, dict) else None
    return GetOrderOut(
        amazon_order_id=order_id,
        order_status=(
            value.get("OrderStatus") if isinstance(value.get("OrderStatus"), str) else None
        ),
        purchase_date=(
            value.get("PurchaseDate") if isinstance(value.get("PurchaseDate"), str) else None
        ),
        order_total_amount=amount if isinstance(amount, str) else None,
        order_total_currency=currency if isinstance(currency, str) else None,
        sales_channel=(
            value.get("SalesChannel") if isinstance(value.get("SalesChannel"), str) else None
        ),
        fulfillment_channel=(
            value.get("FulfillmentChannel")
            if isinstance(value.get("FulfillmentChannel"), str)
            else None
        ),
    )
