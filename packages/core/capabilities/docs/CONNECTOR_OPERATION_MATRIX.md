# Connector Operation Matrix

Each capability is a typed, business-level operation. Repkate does not expose
a generic `call_api` step: that would let a workflow bypass input validation,
intent retrieval, tenant host policy, retry classification, and approval
metadata.

The first implementation of a provider proves connection and HTTP ownership. A
provider becomes workflow-ready only after it has the read and follow-up actions
needed by its target workflows.

## Implemented Workflow Sets

| Provider | Read operations | Write operations | Workflow coverage |
| --- | --- | --- | --- |
| Google Calendar | `get_event`, `list_events` | `create_event`, `update_event`, `delete_event` | Schedule, inspect, reschedule, and approved cancellation |
| Shopify | `list_orders`, `get_order` | `create_draft_order`, `add_order_tags` | Order intake and merchant classification before fulfillment |
| WooCommerce | `list_orders`, `get_order` | `create_order`, `update_order_status` | Store intake, fulfillment handoff, and order lifecycle updates |
| Shiprocket | `get_shipment` | `create_order`, `assign_awb`, `cancel_shipments` | Book courier, obtain AWB, inspect shipment, approved cancellation |
| Amazon SP-API | `list_orders`, `get_order`, `get_report` | `create_report` | Seller order sync and payout/settlement report request and polling |

## Amazon Report Document Boundary

`amazon_sp_api.get_report` yields a `report_document_id` only after processing
is complete. Fetching that document is intentionally not a generic connector
HTTP call: Amazon then returns a short-lived presigned URL on another host.

The runtime must resolve that ID through an Amazon report-document operation and
stream it into the per-run artifact workspace/object storage. The resulting
typed `Artifact` is what parsing and reconciliation steps consume. This keeps
the presigned URL out of workflow state and preserves the runtime's outbound
host policy.

## Next Sets, By Workflow Need

Add operations only when a supported workflow needs them:

1. Google Drive: search, download-to-artifact, upload/update file.
2. Google Sheets: read range, replace range, create spreadsheet/tab.
3. Gmail/Outlook: search/read message and send reply with artifact attachment.
4. Zoho Books/Inventory: read invoice or sales order, update status, attach
   generated artifact.
5. CRM/ATS: lookup/upsert records and update lifecycle stage.
6. Marketplace: Amazon report-document-to-artifact; Flipkart Seller payout
   report operations before enabling the payout reconciliation template.

Do not add full vendor parity by default. The operation is ready when its typed
input, typed output, intent, safety, retry behavior, and tests support one
concrete workflow path end to end.
