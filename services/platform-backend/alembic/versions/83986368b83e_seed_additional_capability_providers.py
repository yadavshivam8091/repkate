"""seed additional capability providers

Revision ID: 83986368b83e
Revises: 4e6a1df4a827
Create Date: 2026-06-29 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from repkate_backend.common.ids import new_id

# revision identifiers, used by Alembic.
revision: str = "83986368b83e"
down_revision: str | Sequence[str] | None = "4e6a1df4a827"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _p(name: str, label: str, ptype: str = "text", required: bool = True) -> dict[str, object]:
    return {"name": name, "label": label, "type": ptype, "required": required}


_SEED: list[dict[str, object]] = [
    # --- Gmail (connector / oauth) ---
    {
        "ref": "connector_ref:gmail",
        "kind": "provider",
        "label": "Gmail",
        "description": "Gmail connector for email workflows.",
        "connection_type": "oauth",
        "deep_link": {"label": "Connect Gmail", "route": "connect/oauth/gmail"},
        "requires_connection": False,
        "invokable": False,
        "sort_order": 40,
    },
    {
        "ref": "connector_ref:gmail:send_email",
        "kind": "action",
        "label": "Send Email",
        "description": "Send an email from Gmail.",
        "params": [_p("to", "Recipient"), _p("subject", "Subject"), _p("body", "Body")],
        "sort_order": 41,
    },
    {
        "ref": "connector_ref:gmail:read_inbox",
        "kind": "action",
        "label": "Read Inbox",
        "description": "Read messages from the Gmail inbox.",
        "sort_order": 42,
    },
    # --- Google Drive (connector / oauth) ---
    {
        "ref": "connector_ref:google_drive",
        "kind": "provider",
        "label": "Google Drive",
        "description": "Google Drive connector for file storage workflows.",
        "connection_type": "oauth",
        "deep_link": {
            "label": "Connect Google Drive",
            "route": "connect/oauth/google_drive",
        },
        "requires_connection": False,
        "invokable": False,
        "sort_order": 50,
    },
    {
        "ref": "connector_ref:google_drive:upload_file",
        "kind": "action",
        "label": "Upload File",
        "description": "Upload a file to Google Drive.",
        "params": [_p("filename", "Filename"), _p("content", "Content")],
        "sort_order": 51,
    },
    {
        "ref": "connector_ref:google_drive:download_file",
        "kind": "action",
        "label": "Download File",
        "description": "Download a file from Google Drive.",
        "params": [_p("file_id", "File ID")],
        "sort_order": 52,
    },
    {
        "ref": "connector_ref:google_drive:list_files",
        "kind": "action",
        "label": "List Files",
        "description": "List files from Google Drive.",
        "sort_order": 53,
    },
    # --- Google Sheets (connector / oauth) ---
    {
        "ref": "connector_ref:google_sheets",
        "kind": "provider",
        "label": "Google Sheets",
        "description": "Google Sheets connector for spreadsheet workflows.",
        "connection_type": "oauth",
        "deep_link": {
            "label": "Connect Google Sheets",
            "route": "connect/oauth/google_sheets",
        },
        "requires_connection": False,
        "invokable": False,
        "sort_order": 60,
    },
    {
        "ref": "connector_ref:google_sheets:read_sheet",
        "kind": "action",
        "label": "Read Sheet",
        "description": "Read values from a Google Sheet.",
        "params": [_p("sheet_id", "Sheet ID"), _p("range", "Range")],
        "sort_order": 61,
    },
    {
        "ref": "connector_ref:google_sheets:write_row",
        "kind": "action",
        "label": "Write Row",
        "description": "Write a row to a Google Sheet.",
        "params": [_p("sheet_id", "Sheet ID"), _p("row_data", "Row Data")],
        "sort_order": 62,
    },
    {
        "ref": "connector_ref:google_sheets:append_row",
        "kind": "action",
        "label": "Append Row",
        "description": "Append a row to a Google Sheet.",
        "params": [_p("sheet_id", "Sheet ID"), _p("row_data", "Row Data")],
        "sort_order": 63,
    },
    # --- Slack (connector / credential) ---
    {
        "ref": "connector_ref:slack",
        "kind": "provider",
        "label": "Slack",
        "description": "Slack connector for workspace messaging.",
        "connection_type": "credential",
        "deep_link": {"label": "Connect Slack", "route": "connect/credential/slack"},
        "requires_connection": False,
        "invokable": False,
        "sort_order": 70,
    },
    {
        "ref": "connector_ref:slack:send_message",
        "kind": "action",
        "label": "Send Message",
        "description": "Send a message to a Slack channel.",
        "params": [_p("channel", "Channel"), _p("text", "Message")],
        "sort_order": 71,
    },
    {
        "ref": "connector_ref:slack:list_channels",
        "kind": "action",
        "label": "List Channels",
        "description": "List available Slack channels.",
        "sort_order": 72,
    },
    # --- Notion (connector / credential) ---
    {
        "ref": "connector_ref:notion",
        "kind": "provider",
        "label": "Notion",
        "description": "Notion connector for pages and databases.",
        "connection_type": "credential",
        "deep_link": {"label": "Connect Notion", "route": "connect/credential/notion"},
        "requires_connection": False,
        "invokable": False,
        "sort_order": 80,
    },
    {
        "ref": "connector_ref:notion:create_page",
        "kind": "action",
        "label": "Create Page",
        "description": "Create a Notion page.",
        "params": [
            _p("parent_id", "Parent ID"),
            _p("title", "Title"),
            _p("content", "Content"),
        ],
        "sort_order": 81,
    },
    {
        "ref": "connector_ref:notion:query_database",
        "kind": "action",
        "label": "Query Database",
        "description": "Query a Notion database.",
        "params": [_p("database_id", "Database ID")],
        "sort_order": 82,
    },
    # --- Razorpay (connector / credential) ---
    {
        "ref": "connector_ref:razorpay",
        "kind": "provider",
        "label": "Razorpay",
        "description": "Razorpay payment connector.",
        "connection_type": "credential",
        "deep_link": {"label": "Connect Razorpay", "route": "connect/credential/razorpay"},
        "requires_connection": False,
        "invokable": False,
        "sort_order": 90,
    },
    {
        "ref": "connector_ref:razorpay:create_payment_link",
        "kind": "action",
        "label": "Create Payment Link",
        "description": "Create a Razorpay payment link.",
        "params": [
            _p("amount", "Amount"),
            _p("currency", "Currency"),
            _p("description", "Description"),
        ],
        "sort_order": 91,
    },
    {
        "ref": "connector_ref:razorpay:fetch_payment",
        "kind": "action",
        "label": "Fetch Payment",
        "description": "Fetch Razorpay payment details.",
        "params": [_p("payment_id", "Payment ID")],
        "sort_order": 92,
    },
    # --- Cashfree (connector / credential) ---
    {
        "ref": "connector_ref:cashfree",
        "kind": "provider",
        "label": "Cashfree",
        "description": "Cashfree payment connector.",
        "connection_type": "credential",
        "deep_link": {"label": "Connect Cashfree", "route": "connect/credential/cashfree"},
        "requires_connection": False,
        "invokable": False,
        "sort_order": 100,
    },
    {
        "ref": "connector_ref:cashfree:create_order",
        "kind": "action",
        "label": "Create Order",
        "description": "Create a Cashfree order.",
        "params": [_p("order_id", "Order ID"), _p("amount", "Amount"), _p("currency", "Currency")],
        "sort_order": 101,
    },
    {
        "ref": "connector_ref:cashfree:check_order_status",
        "kind": "action",
        "label": "Check Order Status",
        "description": "Check a Cashfree order status.",
        "params": [_p("order_id", "Order ID")],
        "sort_order": 102,
    },
    # --- Amazon SP API (connector / credential) ---
    {
        "ref": "connector_ref:amazon_sp_api",
        "kind": "provider",
        "label": "Amazon SP API",
        "description": "Amazon Seller Partner API connector.",
        "connection_type": "credential",
        "deep_link": {
            "label": "Connect Amazon Seller",
            "route": "connect/credential/amazon_sp_api",
        },
        "requires_connection": False,
        "invokable": False,
        "sort_order": 110,
    },
    {
        "ref": "connector_ref:amazon_sp_api:list_orders",
        "kind": "action",
        "label": "List Orders",
        "description": "List Amazon Seller orders.",
        "params": [_p("marketplace_id", "Marketplace ID"), _p("created_after", "Created After")],
        "sort_order": 111,
    },
    {
        "ref": "connector_ref:amazon_sp_api:get_order",
        "kind": "action",
        "label": "Get Order",
        "description": "Get an Amazon Seller order.",
        "params": [_p("order_id", "Order ID")],
        "sort_order": 112,
    },
    # --- Flipkart Seller API (connector / credential) ---
    {
        "ref": "connector_ref:flipkart_seller_api",
        "kind": "provider",
        "label": "Flipkart Seller API",
        "description": "Flipkart Seller API connector.",
        "connection_type": "credential",
        "deep_link": {
            "label": "Connect Flipkart",
            "route": "connect/credential/flipkart_seller_api",
        },
        "requires_connection": False,
        "invokable": False,
        "sort_order": 120,
    },
    {
        "ref": "connector_ref:flipkart_seller_api:list_orders",
        "kind": "action",
        "label": "List Orders",
        "description": "List Flipkart Seller orders.",
        "params": [_p("status", "Status")],
        "sort_order": 121,
    },
    {
        "ref": "connector_ref:flipkart_seller_api:update_shipment",
        "kind": "action",
        "label": "Update Shipment",
        "description": "Update a Flipkart shipment.",
        "params": [_p("shipment_id", "Shipment ID"), _p("status", "Status")],
        "sort_order": 122,
    },
    # --- TRACES Portal (portal / guided_login) ---
    {
        "ref": "portal_ref:traces",
        "kind": "provider",
        "label": "TRACES Portal",
        "description": "TRACES portal for tax document workflows.",
        "connection_type": "guided_login",
        "deep_link": {
            "label": "Connect TRACES",
            "route": "connect/guided-login/traces",
        },
        "requires_connection": False,
        "invokable": False,
        "sort_order": 130,
    },
    {
        "ref": "portal_ref:traces:download_form26as",
        "kind": "action",
        "label": "Download Form 26AS",
        "description": "Download Form 26AS from TRACES.",
        "params": [_p("pan", "PAN"), _p("fy", "Financial Year")],
        "sort_order": 131,
    },
    {
        "ref": "portal_ref:traces:download_tds_certificate",
        "kind": "action",
        "label": "Download TDS Certificate",
        "description": "Download a TDS certificate from TRACES.",
        "params": [_p("tan", "TAN"), _p("quarter", "Quarter")],
        "sort_order": 132,
    },
    # --- EPFO Portal (portal / guided_login) ---
    {
        "ref": "portal_ref:epfo",
        "kind": "provider",
        "label": "EPFO Portal",
        "description": "EPFO portal for provident fund workflows.",
        "connection_type": "guided_login",
        "deep_link": {"label": "Connect EPFO", "route": "connect/guided-login/epfo"},
        "requires_connection": False,
        "invokable": False,
        "sort_order": 140,
    },
    {
        "ref": "portal_ref:epfo:download_ecr",
        "kind": "action",
        "label": "Download ECR",
        "description": "Download an ECR from EPFO.",
        "params": [_p("wage_month", "Wage Month")],
        "sort_order": 141,
    },
    {
        "ref": "portal_ref:epfo:check_pf_balance",
        "kind": "action",
        "label": "Check PF Balance",
        "description": "Check provident fund balance on EPFO.",
        "params": [_p("uan", "UAN")],
        "sort_order": 142,
    },
    # --- MCA21 Portal (portal / guided_login) ---
    {
        "ref": "portal_ref:mca21",
        "kind": "provider",
        "label": "MCA21 Portal",
        "description": "MCA21 portal for company compliance workflows.",
        "connection_type": "guided_login",
        "deep_link": {"label": "Connect MCA21", "route": "connect/guided-login/mca21"},
        "requires_connection": False,
        "invokable": False,
        "sort_order": 150,
    },
    {
        "ref": "portal_ref:mca21:file_annual_return",
        "kind": "action",
        "label": "File Annual Return",
        "description": "File an annual return on MCA21.",
        "params": [_p("cin", "CIN"), _p("fy", "Financial Year")],
        "sort_order": 151,
    },
    {
        "ref": "portal_ref:mca21:fetch_company_details",
        "kind": "action",
        "label": "Fetch Company Details",
        "description": "Fetch company details from MCA21.",
        "params": [_p("cin", "CIN")],
        "sort_order": 152,
    },
]


def upgrade() -> None:
    seed_table = sa.table(
        "capability",
        sa.column("id", sa.String),
        sa.column("ref", sa.String),
        sa.column("kind", sa.String),
        sa.column("label", sa.String),
        sa.column("description", sa.Text),
        sa.column("params", sa.JSON),
        sa.column("connection_type", sa.String),
        sa.column("deep_link", sa.JSON),
        sa.column("requires_connection", sa.Boolean),
        sa.column("invokable", sa.Boolean),
        sa.column("enabled", sa.Boolean),
        sa.column("sort_order", sa.Integer),
    )
    op.bulk_insert(
        seed_table,
        [
            {
                "id": new_id("capability"),
                "description": "",
                "params": [],
                "connection_type": None,
                "deep_link": None,
                "requires_connection": True,
                "invokable": True,
                "enabled": True,
                "sort_order": 0,
                **row,
            }
            for row in _SEED
        ],
    )


def downgrade() -> None:
    refs = ", ".join(f"'{row['ref']}'" for row in _SEED)
    op.execute(f"DELETE FROM capability WHERE ref IN ({refs})")
