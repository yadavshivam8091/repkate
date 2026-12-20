"""Request-shape coverage for the second native HTTP connector batch."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from repkate_capabilities.connectors.amazon_sp_api.capabilities import AmazonSpApiConnector
from repkate_capabilities.connectors.amazon_sp_api.models import ListOrdersIn as AmazonListOrdersIn
from repkate_capabilities.connectors.cashfree.capabilities import CashfreeConnector
from repkate_capabilities.connectors.cashfree.connection import CashfreeConnection
from repkate_capabilities.connectors.cashfree.models import (
    CashfreeCustomerDetails,
    CreateOrderIn,
)
from repkate_capabilities.connectors.google_calendar.capabilities import GoogleCalendarConnector
from repkate_capabilities.connectors.google_calendar.models import CreateEventIn
from repkate_capabilities.connectors.google_contacts.capabilities import GoogleContactsConnector
from repkate_capabilities.connectors.google_contacts.models import (
    CreateContactIn as GoogleContactIn,
)
from repkate_capabilities.connectors.google_docs.capabilities import GoogleDocsConnector
from repkate_capabilities.connectors.google_docs.models import CreateDocumentIn
from repkate_capabilities.connectors.google_drive.capabilities import GoogleDriveConnector
from repkate_capabilities.connectors.google_drive.models import CreateFolderIn
from repkate_capabilities.connectors.google_sheets.capabilities import GoogleSheetsConnector
from repkate_capabilities.connectors.google_sheets.models import AppendValuesIn
from repkate_capabilities.connectors.hubspot.capabilities import HubSpotConnector
from repkate_capabilities.connectors.hubspot.models import CreateContactIn as HubSpotContactIn
from repkate_capabilities.connectors.microsoft_excel.capabilities import MicrosoftExcelConnector
from repkate_capabilities.connectors.microsoft_excel.models import AddTableRowIn
from repkate_capabilities.connectors.microsoft_outlook.capabilities import OutlookConnector
from repkate_capabilities.connectors.microsoft_outlook.models import SendMailIn
from repkate_capabilities.connectors.microsoft_teams.capabilities import MicrosoftTeamsConnector
from repkate_capabilities.connectors.microsoft_teams.models import SendChannelMessageIn
from repkate_capabilities.connectors.notion.capabilities import NotionConnector
from repkate_capabilities.connectors.notion.models import CreatePageIn
from repkate_capabilities.connectors.shiprocket.capabilities import ShiprocketConnector
from repkate_capabilities.connectors.shiprocket.models import (
    CreateOrderIn as ShiprocketCreateOrderIn,
)
from repkate_capabilities.connectors.shiprocket.models import (
    ShiprocketOrderItem,
)
from repkate_capabilities.connectors.shopify.capabilities import ShopifyConnector
from repkate_capabilities.connectors.shopify.models import (
    CreateDraftOrderIn,
    ShopifyDraftOrderLineItem,
)
from repkate_capabilities.connectors.tally_prime.capabilities import TallyPrimeConnector
from repkate_capabilities.connectors.tally_prime.models import (
    CreateSalesVoucherIn,
    CreateSalesVoucherOut,
    TallyVoucherLine,
)
from repkate_capabilities.connectors.woocommerce.capabilities import WooCommerceConnector
from repkate_capabilities.connectors.woocommerce.models import (
    CreateOrderIn as WooCommerceCreateOrderIn,
)
from repkate_capabilities.connectors.woocommerce.models import (
    WooCommerceOrderLineItem,
)
from repkate_capabilities.connectors.zoho_books.capabilities import ZohoBooksConnector
from repkate_capabilities.connectors.zoho_books.models import (
    CreateInvoiceIn,
    InvoiceLineItem,
)
from repkate_capabilities.connectors.zoho_crm.capabilities import ZohoCrmConnector
from repkate_capabilities.connectors.zoho_crm.models import CreateLeadIn
from repkate_capabilities.connectors.zoho_inventory.capabilities import ZohoInventoryConnector
from repkate_capabilities.connectors.zoho_inventory.models import (
    CreateSalesOrderIn,
    SalesOrderLineItem,
)
from repkate_capabilities.connectors.zoho_recruit.capabilities import ZohoRecruitConnector
from repkate_capabilities.connectors.zoho_recruit.models import CreateCandidateIn
from repkate_contracts import ConnectorHttpRequest, ConnectorHttpResponse


@dataclass
class FakeConnectorHttp:
    responses: dict[str, dict[str, Any]]
    requests: list[tuple[str, ConnectorHttpRequest, str]] = field(default_factory=list)

    async def request(
        self, provider: str, request: ConnectorHttpRequest, *, run_id: str
    ) -> ConnectorHttpResponse:
        self.requests.append((provider, request, run_id))
        return ConnectorHttpResponse(status_code=200, body=self.responses[provider])


@dataclass
class FakeContext:
    connector_http: FakeConnectorHttp
    run_id: str = "rn_test"
    tally_prime: Any | None = None


class FakeTallyPrimeBridge:
    async def create_sales_voucher(
        self, params: CreateSalesVoucherIn, *, run_id: str
    ) -> CreateSalesVoucherOut:
        assert params.voucher_number == "INV-42"
        assert run_id == "rn_test"
        return CreateSalesVoucherOut(voucher_number=params.voucher_number, master_id="101")


def test_native_connector_actions_build_provider_owned_requests() -> None:
    asyncio.run(_exercise_native_actions())


async def _exercise_native_actions() -> None:
    fake = FakeConnectorHttp(
        responses={
            "google_drive": {"id": "folder_1", "name": "Reports"},
            "google_sheets": {
                "spreadsheetId": "sheet_1",
                "updates": {"updatedRange": "Sheet1!A1:B1", "updatedRows": 1},
            },
            "google_calendar": {"id": "event_1", "status": "confirmed"},
            "google_contacts": {
                "resourceName": "people/contact_1",
                "names": [{"displayName": "Ada Lovelace"}],
            },
            "google_docs": {"documentId": "doc_1", "title": "Report"},
            "outlook": {},
            "microsoft_teams": {"id": "teams_message_1"},
            "microsoft_excel": {"id": "row_1", "index": 4},
            "zoho_books": {"invoice": {"invoice_id": "invoice_1", "invoice_number": "INV-1"}},
            "zoho_crm": {"data": [{"status": "success", "details": {"id": "lead_1"}}]},
            "zoho_inventory": {
                "salesorder": {"salesorder_id": "order_1", "salesorder_number": "SO-1"}
            },
            "zoho_recruit": {"data": [{"status": "success", "details": {"id": "candidate_1"}}]},
            "cashfree": {"cf_order_id": "cf_1", "order_id": "payment_1"},
            "hubspot": {"id": "hubspot_contact_1"},
            "notion": {"id": "notion_page_1", "url": "https://notion.so/notion_page_1"},
            "shopify": {
                "data": {
                    "draftOrderCreate": {
                        "draftOrder": {
                            "id": "gid://shopify/DraftOrder/1",
                            "name": "#D1",
                            "invoiceUrl": "https://shop.example/draft/1",
                        },
                        "userErrors": [],
                    }
                }
            },
            "woocommerce": {
                "id": 42,
                "number": "42",
                "status": "pending",
                "total": "100.00",
                "currency": "INR",
            },
            "shiprocket": {"order_id": 7, "shipment_id": 8, "status": "NEW"},
            "amazon_sp_api": {
                "payload": {
                    "Orders": [
                        {
                            "AmazonOrderId": "123-456",
                            "OrderStatus": "Unshipped",
                            "PurchaseDate": "2026-07-15T10:00:00Z",
                            "OrderTotal": {"Amount": "100.00", "CurrencyCode": "INR"},
                        }
                    ]
                }
            },
        }
    )
    ctx = FakeContext(connector_http=fake)

    drive = await GoogleDriveConnector().create_folder(CreateFolderIn(name="Reports"), ctx)
    sheets = await GoogleSheetsConnector().append_values(
        AppendValuesIn(spreadsheet_id="sheet_1", range="Sheet1!A1:B1", values=[["a", 1]]),
        ctx,
    )
    calendar = await GoogleCalendarConnector().create_event(
        CreateEventIn(
            summary="Review", start="2026-07-15T10:00:00+05:30", end="2026-07-15T10:30:00+05:30"
        ),
        ctx,
    )
    google_contact = await GoogleContactsConnector().create_contact(
        GoogleContactIn(given_name="Ada", family_name="Lovelace"), ctx
    )
    document = await GoogleDocsConnector().create_document(CreateDocumentIn(title="Report"), ctx)
    outlook = await OutlookConnector().send_mail(
        SendMailIn(to=["ops@example.com"], subject="Done", body="Workflow completed"), ctx
    )
    teams = await MicrosoftTeamsConnector().send_channel_message(
        SendChannelMessageIn(team_id="team_1", channel_id="channel_1", content="Done"), ctx
    )
    excel = await MicrosoftExcelConnector().add_table_row(
        AddTableRowIn(drive_item_id="book_1", table_name="Results", values=["done", 1]), ctx
    )
    books = await ZohoBooksConnector().create_invoice(
        CreateInvoiceIn(
            organization_id="org_1",
            customer_id="customer_1",
            line_items=[InvoiceLineItem(name="Service", rate=1000)],
        ),
        ctx,
    )
    crm = await ZohoCrmConnector().create_lead(CreateLeadIn(last_name="Lovelace"), ctx)
    inventory = await ZohoInventoryConnector().create_sales_order(
        CreateSalesOrderIn(
            organization_id="org_1",
            customer_id="customer_1",
            line_items=[SalesOrderLineItem(item_id="item_1", quantity=1)],
        ),
        ctx,
    )
    recruit = await ZohoRecruitConnector().create_candidate(
        CreateCandidateIn(last_name="Lovelace"), ctx
    )
    cashfree = await CashfreeConnector().create_order(
        CreateOrderIn(
            order_id="payment_1",
            order_amount=1000,
            customer_details=CashfreeCustomerDetails(
                customer_id="customer_1", customer_phone="9999999999"
            ),
        ),
        ctx,
    )
    hubspot = await HubSpotConnector().create_contact(
        HubSpotContactIn(email="ada@example.com"), ctx
    )
    notion = await NotionConnector().create_page(
        CreatePageIn(parent_page_id="parent_1", title="Report"), ctx
    )
    shopify = await ShopifyConnector().create_draft_order(
        CreateDraftOrderIn(
            email="buyer@example.com",
            line_items=[ShopifyDraftOrderLineItem(title="Widget", quantity=1, unit_price="100.00")],
        ),
        ctx,
    )
    woocommerce = await WooCommerceConnector().create_order(
        WooCommerceCreateOrderIn(line_items=[WooCommerceOrderLineItem(product_id=42, quantity=1)]),
        ctx,
    )
    shiprocket = await ShiprocketConnector().create_order(
        ShiprocketCreateOrderIn(
            order_id="order-42",
            order_date="2026-07-15",
            pickup_location="Primary",
            billing_customer_name="Ada",
            billing_address="1 Main Street",
            billing_city="Bengaluru",
            billing_pincode="560001",
            billing_state="Karnataka",
            billing_phone="9999999999",
            order_items=[
                ShiprocketOrderItem(name="Widget", sku="widget", units=1, selling_price=100)
            ],
            sub_total=100,
            length=10,
            breadth=10,
            height=10,
            weight=0.5,
        ),
        ctx,
    )
    amazon = await AmazonSpApiConnector().list_orders(
        AmazonListOrdersIn(marketplace_ids=["A21TJRUUN4KGV"], created_after="2026-07-01T00:00:00Z"),
        ctx,
    )
    ctx.tally_prime = FakeTallyPrimeBridge()
    tally = await TallyPrimeConnector().create_sales_voucher(
        CreateSalesVoucherIn(
            company_name="Example Pvt Ltd",
            voucher_number="INV-42",
            voucher_date="2026-07-15",
            party_ledger_name="Customer",
            lines=[
                TallyVoucherLine(ledger_name="Customer", amount="100.00", is_deemed_positive=True),
                TallyVoucherLine(ledger_name="Sales", amount="100.00", is_deemed_positive=False),
            ],
        ),
        ctx,
    )

    assert drive.folder_id == "folder_1"
    assert sheets.updated_rows == 1
    assert calendar.event_id == "event_1"
    assert google_contact.resource_name == "people/contact_1"
    assert document.document_id == "doc_1"
    assert outlook.accepted
    assert teams.message_id == "teams_message_1"
    assert excel.row_index == 4
    assert books.invoice_id == "invoice_1"
    assert crm.lead_id == "lead_1"
    assert inventory.salesorder_id == "order_1"
    assert recruit.candidate_id == "candidate_1"
    assert cashfree.cf_order_id == "cf_1"
    assert hubspot.contact_id == "hubspot_contact_1"
    assert notion.page_id == "notion_page_1"
    assert shopify.draft_order_id == "gid://shopify/DraftOrder/1"
    assert woocommerce.order_id == 42
    assert shiprocket.shipment_id == 8
    assert amazon.orders[0].amazon_order_id == "123-456"
    assert tally.master_id == "101"

    expected_providers = [
        "google_drive",
        "google_sheets",
        "google_calendar",
        "google_contacts",
        "google_docs",
        "outlook",
        "microsoft_teams",
        "microsoft_excel",
        "zoho_books",
        "zoho_crm",
        "zoho_inventory",
        "zoho_recruit",
        "cashfree",
        "hubspot",
        "notion",
        "shopify",
        "woocommerce",
        "shiprocket",
        "amazon_sp_api",
    ]
    assert [provider for provider, _, _ in fake.requests] == expected_providers
    assert all(
        request.side_effecting
        for provider, request, _ in fake.requests
        if provider != "amazon_sp_api"
    )
    assert not fake.requests[-1][1].side_effecting
    assert fake.requests[1][1].path.endswith(":append")
    assert fake.requests[5][1].expected_statuses == {202}
    assert fake.requests[8][1].query == {"organization_id": "org_1"}
    assert fake.requests[12][1].path == "/orders"
    assert fake.requests[15][1].path.endswith("graphql.json")
    assert fake.requests[16][1].path == "/wp-json/wc/v3/orders"
    assert fake.requests[17][1].path == "/v1/external/orders/create/adhoc"
    assert fake.requests[18][1].query["MarketplaceIds"] == ["A21TJRUUN4KGV"]


def test_cashfree_connection_applies_all_provider_headers() -> None:
    request = CashfreeConnection().validation_request(
        {"client_id": "client", "client_secret": "secret"}
    )
    assert request is not None
    assert request.headers["x-client-id"] == "client"
    assert request.headers["x-client-secret"] == "secret"
    assert request.headers["x-api-version"] == "2025-01-01"
