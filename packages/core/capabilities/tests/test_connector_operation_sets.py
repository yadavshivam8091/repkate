"""Contract coverage for the workflow-ready connector operation sets."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from repkate_capabilities.connectors.amazon_sp_api.capabilities import AmazonSpApiConnector
from repkate_capabilities.connectors.amazon_sp_api.models import (
    CreateReportIn,
    GetReportIn,
)
from repkate_capabilities.connectors.amazon_sp_api.models import (
    GetOrderIn as AmazonGetOrderIn,
)
from repkate_capabilities.connectors.google_calendar.capabilities import GoogleCalendarConnector
from repkate_capabilities.connectors.google_calendar.models import (
    DeleteEventIn,
    GetEventIn,
    ListEventsIn,
    UpdateEventIn,
)
from repkate_capabilities.connectors.shiprocket.capabilities import ShiprocketConnector
from repkate_capabilities.connectors.shiprocket.models import (
    AssignAwbIn,
    CancelShipmentsIn,
    GetShipmentIn,
)
from repkate_capabilities.connectors.shopify.capabilities import ShopifyConnector
from repkate_capabilities.connectors.shopify.models import (
    AddOrderTagsIn,
)
from repkate_capabilities.connectors.shopify.models import (
    GetOrderIn as ShopifyGetOrderIn,
)
from repkate_capabilities.connectors.woocommerce.capabilities import WooCommerceConnector
from repkate_capabilities.connectors.woocommerce.models import (
    GetOrderIn as WooCommerceGetOrderIn,
)
from repkate_capabilities.connectors.woocommerce.models import (
    ListOrdersIn,
    UpdateOrderStatusIn,
)
from repkate_contracts import ConnectorHttpRequest, ConnectorHttpResponse


@dataclass
class RoutingHttp:
    requests: list[tuple[str, ConnectorHttpRequest, str]] = field(default_factory=list)

    async def request(
        self, provider: str, request: ConnectorHttpRequest, *, run_id: str
    ) -> ConnectorHttpResponse:
        self.requests.append((provider, request, run_id))
        status_code, body = _response_for(provider, request)
        return ConnectorHttpResponse(status_code=status_code, body=body)


@dataclass
class Context:
    connector_http: RoutingHttp
    run_id: str = "rn_connector_operations"


def test_connector_operation_sets_use_typed_provider_paths() -> None:
    asyncio.run(_exercise_operation_sets())


async def _exercise_operation_sets() -> None:
    transport = RoutingHttp()
    ctx = Context(connector_http=transport)

    calendar = GoogleCalendarConnector()
    event = await calendar.get_event(GetEventIn(event_id="evt_1"), ctx)
    events = await calendar.list_events(
        ListEventsIn(time_min="2026-07-15T00:00:00Z", time_max="2026-07-16T00:00:00Z"),
        ctx,
    )
    updated_event = await calendar.update_event(
        UpdateEventIn(event_id="evt_1", summary="Updated review"), ctx
    )
    deleted_event = await calendar.delete_event(DeleteEventIn(event_id="evt_1"), ctx)

    shopify = ShopifyConnector()
    shopify_order = await shopify.get_order(
        ShopifyGetOrderIn(order_id="gid://shopify/Order/1"), ctx
    )
    tagged_order = await shopify.add_order_tags(
        AddOrderTagsIn(order_id="gid://shopify/Order/1", tags=["ready-for-courier"]), ctx
    )

    woocommerce = WooCommerceConnector()
    woo_order = await woocommerce.get_order(WooCommerceGetOrderIn(order_id=42), ctx)
    woo_orders = await woocommerce.list_orders(ListOrdersIn(status="processing"), ctx)
    updated_woo_order = await woocommerce.update_order_status(
        UpdateOrderStatusIn(order_id=42, status="completed"), ctx
    )

    shiprocket = ShiprocketConnector()
    shipment = await shiprocket.get_shipment(GetShipmentIn(shipment_id=9), ctx)
    assigned_awb = await shiprocket.assign_awb(AssignAwbIn(shipment_id=9), ctx)
    cancelled_shipments = await shiprocket.cancel_shipments(
        CancelShipmentsIn(awbs=["123456789"]), ctx
    )

    amazon = AmazonSpApiConnector()
    amazon_order = await amazon.get_order(AmazonGetOrderIn(amazon_order_id="123-456"), ctx)
    created_report = await amazon.create_report(
        CreateReportIn(
            report_type="GET_V2_SETTLEMENT_REPORT_DATA_FLAT_FILE_V2",
            marketplace_ids=["A21TJRUUN4KGV"],
            data_start_time="2026-07-01T00:00:00Z",
            data_end_time="2026-07-15T00:00:00Z",
        ),
        ctx,
    )
    report = await amazon.get_report(GetReportIn(report_id=created_report.report_id), ctx)

    assert event.summary == "Review"
    assert events.events[0].event_id == "evt_1"
    assert updated_event.summary == "Updated review"
    assert deleted_event.deleted
    assert shopify_order.tags == ["paid"]
    assert tagged_order.tags == ["paid", "ready-for-courier"]
    assert woo_order.number == "42"
    assert len(woo_orders.orders) == 1
    assert updated_woo_order.status == "completed"
    assert shipment.awb_code == "123456789"
    assert assigned_awb.assigned
    assert cancelled_shipments.status == "success"
    assert amazon_order.amazon_order_id == "123-456"
    assert report.processing_status == "DONE"
    assert report.report_document_id == "doc_1"

    requests = transport.requests
    assert requests[0][1].path.endswith("/events/evt_1")
    assert requests[1][1].query["singleEvents"] is True
    assert requests[2][1].method == "PATCH"
    assert requests[2][1].json_body == {"summary": "Updated review"}
    assert requests[3][1].expected_statuses == {204}
    assert requests[5][1].json_body["variables"]["tags"] == ["ready-for-courier"]
    assert requests[6][1].path.endswith("/orders/42")
    assert requests[7][1].query["status"] == "processing"
    assert requests[8][1].json_body == {"status": "completed"}
    assert requests[9][1].path == "/v1/external/shipments/9"
    assert requests[10][1].json_body == {"shipment_id": 9, "is_return": 0}
    assert requests[11][1].path.endswith("/cancel/shipment/awbs")
    assert requests[12][1].path.endswith("/orders/123-456")
    assert requests[13][1].path == "/reports/2021-06-30/reports"
    assert requests[14][1].path.endswith("/reports/report_1")


def _response_for(provider: str, request: ConnectorHttpRequest) -> tuple[int, Any]:
    if provider == "google_calendar":
        if request.method == "DELETE":
            return 204, None
        if request.method == "GET" and request.path.endswith("/events"):
            return 200, {"items": [_calendar_event("evt_1", "Review")]}
        if request.method == "PATCH":
            return 200, _calendar_event("evt_1", "Updated review")
        return 200, _calendar_event("evt_1", "Review")

    if provider == "shopify":
        query = request.json_body["query"]
        if "TagsAdd" in query:
            return 200, {
                "data": {
                    "tagsAdd": {
                        "node": {
                            "id": "gid://shopify/Order/1",
                            "tags": ["paid", "ready-for-courier"],
                        },
                        "userErrors": [],
                    }
                }
            }
        return 200, {
            "data": {
                "node": {
                    "id": "gid://shopify/Order/1",
                    "name": "#1001",
                    "displayFinancialStatus": "PAID",
                    "tags": ["paid"],
                    "currentTotalPriceSet": {
                        "shopMoney": {"amount": "100.00", "currencyCode": "INR"}
                    },
                }
            }
        }

    if provider == "woocommerce":
        if request.method == "GET" and request.path.endswith("/orders"):
            return 200, [_woo_order("processing")]
        return 200, _woo_order("completed" if request.method == "PUT" else "processing")

    if provider == "shiprocket":
        if request.path.endswith("/shipments/9"):
            return 200, {"data": _shipment_data()}
        if request.path.endswith("/assign/awb"):
            return 200, {
                "awb_assign_status": 1,
                "response": {"data": _shipment_data()},
            }
        return 200, {"status": "success", "message": "Shipment cancellation requested"}

    if provider == "amazon_sp_api":
        if request.path.endswith("/orders/123-456"):
            return 200, {"payload": _amazon_order()}
        if request.method == "POST":
            return 200, {"reportId": "report_1"}
        return 200, {
            "reportId": "report_1",
            "reportType": "GET_V2_SETTLEMENT_REPORT_DATA_FLAT_FILE_V2",
            "processingStatus": "DONE",
            "reportDocumentId": "doc_1",
        }

    raise AssertionError(f"unexpected provider {provider}")


def _calendar_event(event_id: str, summary: str) -> dict[str, Any]:
    return {
        "id": event_id,
        "summary": summary,
        "status": "confirmed",
        "start": {"dateTime": "2026-07-15T10:00:00Z"},
        "end": {"dateTime": "2026-07-15T10:30:00Z"},
    }


def _woo_order(status: str) -> dict[str, Any]:
    return {
        "id": 42,
        "number": "42",
        "status": status,
        "total": "100.00",
        "currency": "INR",
        "customer_id": 7,
    }


def _shipment_data() -> dict[str, Any]:
    return {
        "shipment_id": 9,
        "status": "PICKUP SCHEDULED",
        "awb_code": "123456789",
        "courier_name": "Delhivery",
    }


def _amazon_order() -> dict[str, Any]:
    return {
        "AmazonOrderId": "123-456",
        "OrderStatus": "Unshipped",
        "PurchaseDate": "2026-07-15T10:00:00Z",
        "OrderTotal": {"Amount": "100.00", "CurrencyCode": "INR"},
    }
