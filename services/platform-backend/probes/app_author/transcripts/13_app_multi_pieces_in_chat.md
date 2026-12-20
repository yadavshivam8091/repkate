# Scenario 13_app_multi_pieces_in_chat

model: gpt-5.6-luna  tokens in/out: 36726/1458  cost: $0.00909

## Turn 1
**USER:** One place to see which customers still owe us
**INTENT:** workflow_authoring
**REPLY:** Unpaid invoices, moving Issued → Due → Overdue → Paid.
**CLARIFICATION:** {"kind": "clarification", "items": [{"key": "intake", "question": "Where do your unpaid invoices come from?", "clarification_type": "general", "input_type": "combobox", "options": ["a form", "my email", "WhatsApp", "an accounting system", "I have a spreadsheet already", "I'll add them myself"], "value_type": "string", "default": null, "required": true, "severity": "normal", "resolve_at": "authoring", "section": null}]}

## Turn 2
**USER:** I'll add them myself
**INTENT:** general_message
**REPLY:** Review the proposed setup and approve it when it looks right.
**CARD:** {"kind": "plan_approval", "tool_call_id": "app_b8f1e25ca361", "operations": [{"op": "rename_workflow", "name": "Customer balances"}, {"op": "set_instructions", "instructions": "Invoices, moving Issued \u2192 Due \u2192 Overdue \u2192 Paid. You add them yourself."}], "changes": [{"index": 0, "op": "create_app", "label": "Create 'Customer balances'"}, {"index": 1, "op": "stages", "label": "Stages: Issued \u2192 Due \u2192 Overdue \u2192 Paid"}], "missing": [], "target": {"kind": "app", "id": null}}

## Turn 3
**USER:** Looks good, go ahead.
**INTENT:** 
**APP AT CLAIM:** {"id": "papp_01M1HSEFCBN8ECH3C3B98NGK2Y", "name": "Customer balances", "description": "Invoices, moving Issued \u2192 Due \u2192 Overdue \u2192 Paid. You add them yourself.", "status": "draft"}
**REPLY:** 'Customer balances' is set up. Each one moves Issued → Due → Overdue → Paid. You add them yourself.

## Turn 4
**USER:** Add a part that every Friday at 5pm emails me the customers in my Google Sheet whose invoice is more than 30 days overdue.
**INTENT:** workflow_authoring
**APP AT CLAIM:** {"id": "papp_01M1HSEFCBN8ECH3C3B98NGK2Y", "name": "Customer balances", "description": "Invoices, moving Issued \u2192 Due \u2192 Overdue \u2192 Paid. You add them yourself.", "status": "draft", "spec": {"entity": "Invoice", "intake": "manual", "stages": ["Issued", "Due", "Overdue", "Paid"]}}
**REPLY:** Review the proposed setup and approve it when it looks right.
**CARD:** {"kind": "plan_approval", "tool_call_id": "call_oqVLi3K6OWRFzXZ5D9LoWQbc", "operations": [{"op": "rename_workflow", "name": "Weekly overdue invoice report"}, {"op": "add_trigger", "capability_ref": "logic.schedule.cron", "name": "Every Friday at 5:00 PM UTC", "input": {"cron_expression": "0 17 * * 5", "timezone": "UTC"}}, {"op": "add_step", "step_id": "get_many_rows", "capability_ref": "connector.google_sheets.get-many-rows", "name": "Read invoice rows", "input": {"first_row_headers": true}}, {"op": "add_step", "step_id": "apply", "capability_ref": "transform.jsonata.apply", "name": "Find invo

## Turn 5
**USER:** Looks good, go ahead.
**INTENT:** 
**APP AT CLAIM:** {"id": "papp_01M1HSEFCBN8ECH3C3B98NGK2Y", "name": "Customer balances", "description": "Invoices, moving Issued \u2192 Due \u2192 Overdue \u2192 Paid. You add them yourself.", "status": "draft", "spec": {"entity": "Invoice", "intake": "manual", "stages": ["Issued", "Due", "Overdue", "Paid"]}}
**REPLY:** Every Friday at 5:00 PM UTC, this will find Google Sheet customers with invoices over 30 days overdue and email you a formatted list.

'Weekly overdue invoice report' is set up and added to your app.
**OPEN_PANEL:** {"panel": "workflow", "workflow_id": "wf_01M1HSFT8S45RQ9QHQ2FN71HW5", "version_id": "wfv_01M1HSFT9AQ8T16T2X3RFMM5JK"}
**EXEC_OFFER:** {"kind": "execution", "action": "publish", "workflow_id": "wf_01M1HSFT8S45RQ9QHQ2FN71HW5", "version_id": "wfv_01M1HSFT9AQ8T16T2X3RFMM5JK"}

## Turn 6
**USER:** Also add an assistant that reads replies customers send to my Gmail about their dues and decides for itself how to handle each one — log a promised date, flag a dispute for me, or draft a polite nudge for my approval.
**INTENT:** workflow_authoring
**APP AT CLAIM:** {"id": "papp_01M1HSEFCBN8ECH3C3B98NGK2Y", "name": "Customer balances", "description": "Invoices, moving Issued \u2192 Due \u2192 Overdue \u2192 Paid. You add them yourself.", "status": "draft", "spec": {"entity": "Invoice", "intake": "manual", "stages": ["Issued", "Due", "Overdue", "Paid"]}}
**REPLY:** Which Gmail label or inbox should it monitor?
**CLARIFICATION:** {"kind": "clarification", "items": [{"key": "balances_system", "question": "Where is the \u201cCustomer balances\u201d invoice data stored, so promised payment dates can be matched and updated?", "clarification_type": "general", "input_type": "combobox", "options": ["Xero", "Google Sheets"], "value_type": "string", "default": null, "required": true, "severity": "normal", "resolve_at": "authoring", "section": null}, {"key": "dispute_destination", "question": "Where should invoice disputes be flagged for you?", "clarification_type": "general", "input_type": "combobox", "options": ["Google Tasks"

## Turn 7
**USER:** Gmail
**INTENT:** workflow_authoring
**APP AT CLAIM:** {"id": "papp_01M1HSEFCBN8ECH3C3B98NGK2Y", "name": "Customer balances", "description": "Invoices, moving Issued \u2192 Due \u2192 Overdue \u2192 Paid. You add them yourself.", "status": "draft", "spec": {"entity": "Invoice", "intake": "manual", "stages": ["Issued", "Due", "Overdue", "Paid"]}}
**REPLY:** Please answer the question shown on screen so I can finish setting this up.
**CLARIFICATION:** {"kind": "clarification", "items": [{"key": "invoice_records_system", "question": "I can monitor Gmail and classify replies, but I can\u2019t find a catalog connector named \u201cCustomer balances.\u201d Which connected system contains the Invoice records?", "clarification_type": "general", "input_type": "combobox", "options": ["Airtable", "Base44", "FreeAgent"], "value_type": "string", "default": null, "required": true, "severity": "normal", "resolve_at": "authoring", "section": null}]}

## Turn 8
**USER:** what parts does my app have now?
**INTENT:** information
**APP AT CLAIM:** {"id": "papp_01M1HSEFCBN8ECH3C3B98NGK2Y", "name": "Customer balances", "description": "Invoices, moving Issued \u2192 Due \u2192 Overdue \u2192 Paid. You add them yourself.", "status": "draft", "spec": {"entity": "Invoice", "intake": "manual", "stages": ["Issued", "Due", "Overdue", "Paid"]}}
**REPLY:** Your app currently has one part:

- **Weekly overdue invoice report** — **unpublished**
  - Runs every Friday at **5:00 PM UTC**
  - Finds customers in your Google Sheet whose invoices are more than 30 days overdue
  - Emails you a formatted list

The Gmail assistant hasn’t been added yet.

### notes
```json
[
  "cards: 2; targets: [{'kind': 'app', 'id': None}, {'kind': 'workflow', 'id': None}]",
  "apps: 1, sections: 1",
  "workflows: [('Weekly overdue invoice report', 'workflow')]",
  "intents: ['workflow_authoring', 'general_message', '', 'workflow_authoring', '', 'workflow_authoring', 'workflow_authoring', 'information']"
]
```
### db_after
```json
{
  "apps": [
    {
      "id": "papp_01M1HSEFCBN8ECH3C3B98NGK2Y",
      "name": "Customer balances",
      "status": "draft"
    }
  ],
  "sections": [
    {
      "id": "pasec_01M1HSFVKKEX2RZ2XJMG5XFPHC",
      "name": "Weekly overdue invoice report",
      "workflow_id": "wf_01M1HSFT8S45RQ9QHQ2FN71HW5",
      "design_status": "unpublished",
      "app_id": "papp_01M1HSEFCBN8ECH3C3B98NGK2Y"
    }
  ],
  "workflows": [
    {
      "id": "wf_01M1HSFT8S45RQ9QHQ2FN71HW5",
      "name": "Weekly overdue invoice report",
      "kind": "workflow",
      "status": "draft"
    }
  ]
}
```