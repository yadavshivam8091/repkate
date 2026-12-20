# Scenario 4_focus_reference

model: gpt-5.6-luna  tokens in/out: 8495/467  cost: $0.00226

## Turn 1
**USER:** Let's work on the Order Tracker part.
**INTENT:** workflow_authoring
**REPLY:** Where do your orders come from — a form, email, WhatsApp, or somewhere else?

## Turn 2
**USER:** change this
**INTENT:** workflow_authoring
**REPLY:** What would you like to change in the Order Tracker—its name, how orders are captured, or something else?

## Turn 3
**USER:** actually, the reminder one
**INTENT:** workflow_authoring
**REPLY:** Now working on **Payment Reminder**. What would you like to change?

### db_after
```json
{
  "apps": [
    {
      "id": "papp_01M1AK6FTMG7JJCHFPBV559SCY",
      "name": "probe-focus-app",
      "status": "draft"
    }
  ],
  "sections": [
    {
      "id": "pasec_01M1AK6FTMECGYPMNGCAMXDC9G",
      "name": "Order Tracker",
      "workflow_id": "wf_01M1AK6FR2119FFN6Y135WCQWH",
      "design_status": "unpublished",
      "app_id": "papp_01M1AK6FTMG7JJCHFPBV559SCY"
    },
    {
      "id": "pasec_01M1AK6FTMMEMYB2K83YS58N16",
      "name": "Payment Reminder",
      "workflow_id": "wf_01M1AK6FSY3AFA58C263E283B5",
      "design_status": "unpublished",
      "app_id": "papp_01M1AK6FTMG7JJCHFPBV559SCY"
    }
  ],
  "workflows": [
    {
      "id": "wf_01M1AK6FR2119FFN6Y135WCQWH",
      "name": "Interview Slot Offers on WhatsApp"
    },
    {
      "id": "wf_01M1AK6FSY3AFA58C263E283B5",
      "name": "ProfitBooks Overdue Invoice Reminders on WhatsApp"
    }
  ]
}
```
### pieces
```json
[
  {
    "id": "pasec_01M1AK6FTMECGYPMNGCAMXDC9G",
    "name": "Order Tracker",
    "workflow_id": "wf_01M1AK6FR2119FFN6Y135WCQWH",
    "design_status": "pending",
    "app_id": "papp_01M1AK6FTMG7JJCHFPBV559SCY"
  },
  {
    "id": "pasec_01M1AK6FTMMEMYB2K83YS58N16",
    "name": "Payment Reminder",
    "workflow_id": "wf_01M1AK6FSY3AFA58C263E283B5",
    "design_status": "pending",
    "app_id": "papp_01M1AK6FTMG7JJCHFPBV559SCY"
  }
]
```
### focus_log
```json
[
  [
    "after 'work on Order Tracker'",
    "wf_01M1AK6FR2119FFN6Y135WCQWH"
  ],
  [
    "after 'change this' (focus set)",
    "wf_01M1AK6FR2119FFN6Y135WCQWH"
  ],
  [
    "after 'the reminder one'",
    "wf_01M1AK6FSY3AFA58C263E283B5"
  ]
]
```