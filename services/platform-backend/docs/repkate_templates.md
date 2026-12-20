# RepKate Curated Workflow Templates

Auto-generated from validated template JSONs. All templates pass WorkflowJson Pydantic validation.

## Auto Invoice Generator & Payment Collector

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_auto_invoice_collector",
  "version": "1.0.0",
  "name": "Auto Invoice Generator & Payment Collector",
  "inputs": [
    {
      "name": "accounting_software",
      "type": "string",
      "required": true,
      "label": "Accounting Software",
      "description": "tally or profitbooks"
    },
    {
      "name": "payment_gateway",
      "type": "string",
      "required": true,
      "label": "Payment Gateway",
      "description": "phonepe, paytm, or bharatpe"
    },
    {
      "name": "auto_reminder_days",
      "type": "number",
      "required": false,
      "label": "Payment Reminder After (Days)"
    }
  ],
  "steps": [
    {
      "id": "step_create_invoice",
      "category": "connector",
      "provider": "profitbooks",
      "action": "create_invoice",
      "capabilityRef": "connector.profitbooks.create_invoice",
      "purpose": "Generate invoice in ProfitBooks with line items, GST, customer details",
      "name": "Create Invoice",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "due_days": 15
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_invoice",
      "category": "connector",
      "provider": "profitbooks",
      "action": "send_invoice",
      "capabilityRef": "connector.profitbooks.send_invoice",
      "purpose": "Email invoice to customer via ProfitBooks",
      "name": "Email Invoice",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "invoice_id": {
          "$ref": "steps.step_create_invoice.output.invoice_id"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_whatsapp_invoice",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_template_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_template_message",
      "purpose": "Send invoice via WhatsApp with payment link \u2014 RepKate platform creds",
      "name": "WhatsApp Invoice + Payment Link",
      "input": {
        "template": "invoice_with_payment_link",
        "parameters": {
          "invoice_number": {
            "$ref": "steps.step_create_invoice.output.invoice_number"
          },
          "amount": {
            "$ref": "steps.step_create_invoice.output.total"
          },
          "due_date": {
            "$ref": "steps.step_create_invoice.output.due_date"
          },
          "payment_link": {
            "$ref": "steps.step_create_invoice.output.payment_link"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_wait_payment",
      "category": "connector",
      "provider": "phonepe",
      "action": "check_status",
      "capabilityRef": "connector.phonepe.check_status",
      "purpose": "Monitor for payment within due period",
      "name": "Check Payment Status",
      "credential_ref": "credential_ref:phonepe",
      "required_refs": [
        "credential_ref:phonepe"
      ],
      "input": {
        "order_id": {
          "$ref": "steps.step_create_invoice.output.invoice_id"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_mark_paid",
      "category": "connector",
      "provider": "profitbooks",
      "action": "record_payment",
      "capabilityRef": "connector.profitbooks.record_payment",
      "purpose": "Mark invoice as paid in ProfitBooks after payment received",
      "name": "Mark Invoice Paid",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "invoice_id": {
          "$ref": "steps.step_create_invoice.output.invoice_id"
        },
        "payment_reference": {
          "$ref": "steps.step_wait_payment.output.transaction_id"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_receipt",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send payment receipt to customer \u2014 RepKate platform WhatsApp",
      "name": "Send Payment Receipt",
      "input": {
        "body": "Payment Received!\n\nInvoice: #{{$.steps.step_create_invoice.output.invoice_number}}\nAmount: {{$.steps.step_create_invoice.output.total}}\nReference: {{$.steps.step_wait_payment.output.transaction_id}}\n\nThank you for your payment!"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_reminder",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send payment reminder after due days \u2014 RepKate platform WhatsApp",
      "name": "Payment Reminder",
      "input": {
        "body": "Reminder: Invoice #{{$.steps.step_create_invoice.output.invoice_number}} for {{$.steps.step_create_invoice.output.total}} is pending.\n\nPay now: {{$.steps.step_create_invoice.output.payment_link}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:profitbooks",
      "kind": "credential",
      "provider_ref": "connector_ref:profitbooks",
      "required": true,
      "label": "ProfitBooks Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:phonepe",
      "kind": "credential",
      "provider_ref": "connector_ref:phonepe",
      "required": true,
      "label": "PhonePe Payment Gateway",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "phonepe",
    "profitbooks",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_auto_invoice_collector",
    "slug": "auto-invoice-payment-collector",
    "name": "Auto Invoice Generator & Payment Collector",
    "description": "Work done \u2192 auto-generated invoice \u2192 sent via WhatsApp + email with UPI payment link \u2192 auto-detect payment \u2192 mark paid \u2192 send receipt.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "banking",
  "tags": [
    "finance",
    "invoice",
    "payment",
    "upi",
    "whatsapp"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 3,
  "risk_level": "low",
  "human_review_required": false
}
```

## Catalog Sync & Consistency Guard

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_catalog_sync_guard",
  "version": "1.0.0",
  "name": "Catalog Sync & Consistency Guard",
  "inputs": [
    {
      "name": "monitored_platforms",
      "type": "json",
      "required": true,
      "label": "Platforms to Monitor",
      "description": "Ecommerce platforms to check for price/stock mismatches."
    },
    {
      "name": "price_diff_threshold_percent",
      "type": "number",
      "required": false,
      "label": "Price Difference Alert %",
      "description": "Alert when price differs by this percentage across platforms."
    },
    {
      "name": "master_platform",
      "type": "string",
      "required": true,
      "label": "Master Platform",
      "description": "The 'source of truth' platform. All others sync to match."
    },
    {
      "name": "seller_whatsapp",
      "type": "string",
      "required": true,
      "label": "Seller WhatsApp",
      "description": "WhatsApp number for mismatch alerts."
    }
  ],
  "steps": [
    {
      "id": "step_pull_flipkart_catalog",
      "category": "connector",
      "provider": "flipkart",
      "action": "get_listing",
      "capabilityRef": "connector.flipkart.get_listing",
      "purpose": "Pull all active listings from Flipkart",
      "name": "Pull Flipkart Catalog",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "listing_ids": "ALL"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_meesho_catalog",
      "category": "connector",
      "provider": "meesho",
      "action": "list_products",
      "capabilityRef": "connector.meesho.list_products",
      "purpose": "Pull all products from Meesho",
      "name": "Pull Meesho Catalog",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_amazon_catalog",
      "category": "connector",
      "provider": "amazon_sp_api",
      "action": "get_listings",
      "capabilityRef": "connector.amazon_sp_api.get_listings",
      "purpose": "Pull all listings from Amazon [CUSTOM CONNECTOR NEEDED]",
      "name": "Pull Amazon Catalog",
      "credential_ref": "credential_ref:amazon_sp_api",
      "required_refs": [
        "credential_ref:amazon_sp_api"
      ],
      "input": {
        "status": "active"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_compare",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "compare_catalogs",
      "capabilityRef": "ai_agent.repkate_ai.compare_catalogs",
      "purpose": "AI compares catalogs across platforms, detects mismatches, prioritizes by severity",
      "name": "AI Catalog Comparison",
      "input": {
        "flipkart": {
          "$ref": "steps.step_pull_flipkart_catalog.output"
        },
        "meesho": {
          "$ref": "steps.step_pull_meesho_catalog.output"
        },
        "amazon": {
          "$ref": "steps.step_pull_amazon_catalog.output"
        },
        "price_diff_threshold": {
          "$ref": "inputs.price_diff_threshold_percent"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_alert_seller",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send catalog mismatch alerts to seller",
      "name": "Catalog Alert to Seller",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.seller_whatsapp"
        },
        "body": "Catalog Sync Alert:\n\n{{$.steps.step_ai_compare.output.mismatch_summary}}\n\nTap to fix all with 1-click sync."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_human_sync",
      "category": "human",
      "kind": "human",
      "purpose": "Seller reviews mismatches and chooses to sync all to master platform",
      "name": "Approve Catalog Sync",
      "input": {
        "mismatches": {
          "$ref": "steps.step_ai_compare.output.mismatches"
        },
        "master_platform": {
          "$ref": "inputs.master_platform"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_sync_flipkart",
      "category": "connector",
      "provider": "flipkart",
      "action": "update_price",
      "capabilityRef": "connector.flipkart.update_price",
      "purpose": "Sync Flipkart prices to match master",
      "name": "Sync Flipkart Prices",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "updates": {
          "$ref": "steps.step_human_sync.output.flipkart_updates"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_sync_flipkart_stock",
      "category": "connector",
      "provider": "flipkart",
      "action": "update_inventory",
      "capabilityRef": "connector.flipkart.update_inventory",
      "purpose": "Sync Flipkart stock to match master",
      "name": "Sync Flipkart Stock",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "updates": {
          "$ref": "steps.step_human_sync.output.flipkart_stock_updates"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_sync_meesho",
      "category": "connector",
      "provider": "meesho",
      "action": "update_price",
      "capabilityRef": "connector.meesho.update_price",
      "purpose": "Sync Meesho prices to match master",
      "name": "Sync Meesho Prices",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "updates": {
          "$ref": "steps.step_human_sync.output.meesho_updates"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_sync_meesho_stock",
      "category": "connector",
      "provider": "meesho",
      "action": "update_inventory",
      "capabilityRef": "connector.meesho.update_inventory",
      "purpose": "Sync Meesho stock to match master",
      "name": "Sync Meesho Stock",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "updates": {
          "$ref": "steps.step_human_sync.output.meesho_stock_updates"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_confirm_sync",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Confirm sync complete to seller",
      "name": "Sync Confirmation",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.seller_whatsapp"
        },
        "body": "Catalog synced to match {{$.inputs.master_platform}}.\n{{$.steps.step_human_sync.output.sync_summary}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:flipkart",
      "kind": "credential",
      "provider_ref": "connector_ref:flipkart",
      "required": true,
      "label": "Flipkart Seller Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:meesho",
      "kind": "credential",
      "provider_ref": "connector_ref:meesho",
      "required": true,
      "label": "Meesho Supplier Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:amazon_sp_api",
      "kind": "credential",
      "provider_ref": "connector_ref:amazon_sp_api",
      "required": false,
      "label": "Amazon Seller Central",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "0 1 * * *",
    "timezone": "Asia/Kolkata",
    "input_json": {
      "monitored_platforms": [
        "flipkart",
        "meesho"
      ],
      "master_platform": "flipkart"
    }
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "amazon_sp_api",
    "flipkart",
    "meesho",
    "repkate_ai",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_catalog_sync_guard",
    "slug": "catalog-sync-consistency-guard",
    "name": "Catalog Sync & Consistency Guard",
    "description": "Daily scan of all platforms \u2192 detect price/stock/title mismatches \u2192 alert seller \u2192 one-click sync all to master platform.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "marketplace",
  "tags": [
    "ecommerce",
    "catalog",
    "sync",
    "price",
    "inventory"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 4,
  "risk_level": "low",
  "human_review_required": true
}
```

## Customer Credit & Recovery Automation

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_credit_recovery",
  "version": "1.0.0",
  "name": "Customer Credit & Recovery Automation",
  "inputs": [
    {
      "name": "seller_whatsapp",
      "type": "string",
      "required": true,
      "label": "Seller WhatsApp",
      "description": "WhatsApp number for critical escalation alerts."
    },
    {
      "name": "accounting_software",
      "type": "string",
      "required": true,
      "label": "Accounting Software",
      "description": "tally or profitbooks"
    },
    {
      "name": "default_due_days",
      "type": "number",
      "required": false,
      "label": "Default Payment Terms (Days)",
      "description": "Net N days for new credit customers."
    },
    {
      "name": "critical_escalation_days",
      "type": "number",
      "required": false,
      "label": "Critical Escalation (Days Overdue)",
      "description": "Escalate to seller after this many days overdue."
    },
    {
      "name": "auto_block_days",
      "type": "number",
      "required": false,
      "label": "Auto-Block (Days Overdue)",
      "description": "Automatically block credit for customers this many days overdue."
    }
  ],
  "steps": [
    {
      "id": "step_check_dues",
      "category": "connector",
      "provider": "tally",
      "action": "receivables",
      "capabilityRef": "connector.tally.receivables",
      "purpose": "Pull all outstanding credit invoices from Tally",
      "name": "Pull Outstanding Dues",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {
        "as_of": "today"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_check_dues_pb",
      "category": "connector",
      "provider": "profitbooks",
      "action": "list_invoices",
      "capabilityRef": "connector.profitbooks.list_invoices",
      "purpose": "Pull all unpaid credit invoices from ProfitBooks",
      "name": "Pull Outstanding Dues (ProfitBooks)",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "status": "unpaid",
        "payment_mode": "credit"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_score",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "credit_scoring",
      "capabilityRef": "ai_agent.repkate_ai.credit_scoring",
      "purpose": "AI scores each credit customer by payment behavior",
      "name": "AI Credit Scoring",
      "input": {
        "dues": {
          "tally": {
            "$ref": "steps.step_check_dues.output"
          },
          "profitbooks": {
            "$ref": "steps.step_check_dues_pb.output"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_reminders",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_template_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_template_message",
      "purpose": "Send payment reminders based on due date proximity",
      "name": "Send Payment Reminders",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "recipients": {
          "$ref": "steps.step_ai_score.output.reminder_list"
        },
        "template": "payment_reminder",
        "parameters": {
          "customer_name": {
            "$ref": "steps.step_ai_score.output.customer_name"
          },
          "amount": {
            "$ref": "steps.step_ai_score.output.amount"
          },
          "days_overdue": {
            "$ref": "steps.step_ai_score.output.days_overdue"
          },
          "invoice_number": {
            "$ref": "steps.step_ai_score.output.invoice_number"
          },
          "payment_link": {
            "$ref": "steps.step_ai_score.output.payment_link"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_escalate_critical",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Escalate critical overdue accounts (>15 days) to seller",
      "name": "Critical Escalation to Seller",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.seller_whatsapp"
        },
        "body": "URGENT: Credit Recovery Alert\n\nCustomer: {{$.steps.step_ai_score.output.critical_customer}}\nAmount: {{$.steps.step_ai_score.output.critical_amount}}\nDays Overdue: {{$.steps.step_ai_score.output.critical_days}}\nPayment History: {{$.steps.step_ai_score.output.critical_history}}\n\nRecommended Actions:\n{{$.steps.step_ai_score.output.critical_actions}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_generate_legal_notice",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "generate_legal_notice",
      "capabilityRef": "ai_agent.repkate_ai.generate_legal_notice",
      "purpose": "Auto-generate legal notice draft for long-overdue (>30 days) accounts",
      "name": "Generate Legal Notice Draft",
      "input": {
        "customer_details": {
          "$ref": "steps.step_ai_score.output.long_overdue"
        },
        "auto_block_days": {
          "$ref": "inputs.auto_block_days"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_block_credit",
      "category": "connector",
      "provider": "profitbooks",
      "action": "get_customer",
      "capabilityRef": "connector.profitbooks.get_customer",
      "purpose": "Mark customer credit as blocked in ProfitBooks",
      "name": "Block Customer Credit",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "customer_ids": {
          "$ref": "steps.step_ai_score.output.block_list"
        },
        "credit_limit": 0
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_log_report",
      "category": "connector",
      "provider": "google_sheets",
      "action": "append_rows",
      "capabilityRef": "connector.google_sheets.append_rows",
      "purpose": "Log credit aging report to Google Sheets",
      "name": "Credit Aging Report",
      "credential_ref": "credential_ref:google",
      "required_refs": [
        "credential_ref:google"
      ],
      "input": {
        "sheet_name": "Credit Aging",
        "rows": {
          "$ref": "steps.step_ai_score.output.aging_report"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:tally",
      "kind": "credential",
      "provider_ref": "connector_ref:tally",
      "required": false,
      "label": "Tally Connection",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:profitbooks",
      "kind": "credential",
      "provider_ref": "connector_ref:profitbooks",
      "required": false,
      "label": "ProfitBooks Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:google",
      "kind": "credential",
      "provider_ref": "connector_ref:google_sheets",
      "required": false,
      "label": "Google Sheets",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "0 9 * * *",
    "timezone": "Asia/Kolkata"
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "google_sheets",
    "profitbooks",
    "repkate_ai",
    "tally",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_credit_recovery",
    "slug": "credit-recovery-automation",
    "name": "Customer Credit & Recovery Automation",
    "description": "Track credit dues \u2192 AI risk score \u2192 automated reminder sequence \u2192 critical escalation \u2192 auto-block repeat defaulters \u2192 legal notice draft.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "banking",
  "tags": [
    "finance",
    "credit",
    "recovery",
    "collections",
    "reminders"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 5,
  "risk_level": "low",
  "human_review_required": true
}
```

## E-Way Bill Generator for Shipments

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_eway_bill_generator",
  "version": "1.0.0",
  "name": "E-Way Bill Generator for Shipments",
  "inputs": [
    {
      "name": "gstin",
      "type": "string",
      "required": true,
      "label": "GSTIN",
      "description": "Your GST identification number."
    },
    {
      "name": "shipping_provider",
      "type": "string",
      "required": true,
      "label": "Shipping Provider"
    },
    {
      "name": "eway_bill_threshold",
      "type": "number",
      "required": false,
      "label": "E-Way Bill Value Threshold",
      "description": "Generate e-way bill for shipments above this value (default 50000)."
    },
    {
      "name": "owner_whatsapp",
      "type": "string",
      "required": true,
      "label": "Owner WhatsApp",
      "description": "For OTP relay and alerts."
    }
  ],
  "steps": [
    {
      "id": "step_detect_shipment",
      "category": "connector",
      "provider": "shiprocket",
      "action": "get_order",
      "capabilityRef": "connector.shiprocket.get_order",
      "purpose": "Detect new shipment ready for dispatch",
      "name": "Detect New Shipment",
      "credential_ref": "credential_ref:shiprocket",
      "required_refs": [
        "credential_ref:shiprocket"
      ],
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_generate_eway",
      "category": "browser",
      "kind": "browser",
      "provider": "gst_portal",
      "action": "generate_eway_bill",
      "capabilityRef": "browser.gst_portal.generate_eway_bill",
      "purpose": "Login to e-way bill portal via browser, fill Part-A + Part-B, generate [BROWSER NEEDED] [OTP NEEDED]",
      "name": "Generate E-Way Bill",
      "credential_ref": "credential_ref:gst_portal",
      "required_refs": [
        "credential_ref:gst_portal"
      ],
      "input": {
        "gstin": {
          "$ref": "inputs.gstin"
        },
        "from_gstin": {
          "$ref": "inputs.gstin"
        },
        "to_gstin": {
          "$ref": "steps.step_detect_shipment.output.destination_gstin"
        },
        "from_state": {
          "$ref": "steps.step_detect_shipment.output.origin_state"
        },
        "to_state": {
          "$ref": "steps.step_detect_shipment.output.destination_state"
        },
        "invoice_number": {
          "$ref": "steps.step_detect_shipment.output.invoice_number"
        },
        "invoice_value": {
          "$ref": "steps.step_detect_shipment.output.value"
        },
        "hsn_code": {
          "$ref": "steps.step_detect_shipment.output.hsn_code"
        },
        "vehicle_number": {
          "$ref": "steps.step_detect_shipment.output.vehicle_number"
        },
        "transport_mode": {
          "$ref": "steps.step_detect_shipment.output.transport_mode"
        },
        "requires_otp": true
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_attach_eway",
      "category": "connector",
      "provider": "shiprocket",
      "action": "generate_awb",
      "capabilityRef": "connector.shiprocket.generate_awb",
      "purpose": "Attach e-way bill number to shipment order in Shiprocket",
      "name": "Attach E-Way Bill to Shipment",
      "credential_ref": "credential_ref:shiprocket",
      "required_refs": [
        "credential_ref:shiprocket"
      ],
      "input": {
        "order_id": {
          "$ref": "steps.step_detect_shipment.output.order_id"
        },
        "eway_bill_number": {
          "$ref": "steps.step_generate_eway.output.eway_bill_number"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_notify_eway",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Notify owner with e-way bill details and validity \u2014 RepKate platform WhatsApp",
      "name": "E-Way Bill Notification",
      "input": {
        "to": {
          "$ref": "inputs.owner_whatsapp"
        },
        "body": "E-Way Bill Generated!\n\nEBN: {{$.steps.step_generate_eway.output.eway_bill_number}}\nValid Until: {{$.steps.step_generate_eway.output.valid_until}}\nShipment: #{{$.steps.step_detect_shipment.output.order_id}}\nValue: {{$.steps.step_detect_shipment.output.value}}\nVehicle: {{$.steps.step_detect_shipment.output.vehicle_number}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_track_expiry",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Alert before e-way bill expires if shipment still in transit \u2014 RepKate platform",
      "name": "Expiry Alert",
      "input": {
        "to": {
          "$ref": "inputs.owner_whatsapp"
        },
        "body": "E-Way Bill Expiring!\n\nEBN: {{$.steps.step_generate_eway.output.eway_bill_number}}\nExpires: {{$.steps.step_generate_eway.output.valid_until}}\nExtend before expiry to avoid penalties."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "triggers": [
    {
      "id": "trigger_shipment_created",
      "capabilityRef": "connector.shiprocket.webhook_order_created",
      "input": {}
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:shiprocket",
      "kind": "credential",
      "provider_ref": "connector_ref:shiprocket",
      "required": true,
      "label": "Shiprocket Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:gst_portal",
      "kind": "credential",
      "provider_ref": "connector_ref:gst_portal",
      "required": true,
      "label": "GST Portal Credentials",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "gst_portal",
    "shiprocket",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_eway_bill_generator",
    "slug": "eway-bill-generator-shipments",
    "name": "E-Way Bill Generator for Shipments",
    "description": "Shipment created \u2192 check if e-way bill needed (inter-state or > 50K) \u2192 browser auto-generate on GST portal (OTP) \u2192 attach to shipment.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "gst",
  "tags": [
    "gst",
    "e-way-bill",
    "logistics",
    "browser",
    "otp"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 4,
  "risk_level": "low",
  "human_review_required": false
}
```

## Expense Reimbursement with GST Reconciliation

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_expense_gst_reimbursement",
  "version": "1.0.0",
  "name": "Expense Reimbursement with GST Reconciliation",
  "inputs": [
    {
      "name": "receipt_image",
      "type": "string",
      "required": true,
      "label": "Receipt Image",
      "description": "Photo of the expense receipt/bill."
    },
    {
      "name": "employee_id",
      "type": "string",
      "required": true,
      "label": "Employee ID",
      "description": "Employee identifier for payroll/accounting."
    },
    {
      "name": "employee_whatsapp",
      "type": "string",
      "required": true,
      "label": "Employee WhatsApp",
      "description": "WhatsApp number for reimbursement confirmation."
    },
    {
      "name": "auto_approve_threshold",
      "type": "number",
      "required": false,
      "label": "Auto-Approve Threshold (\u20b9)",
      "description": "Expenses below this amount are auto-approved. Default 500."
    }
  ],
  "steps": [
    {
      "id": "step_ocr",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "ocr_receipt",
      "capabilityRef": "ai_agent.repkate_ai.ocr_receipt",
      "purpose": "Extract structured data from receipt image using AI OCR",
      "name": "AI Receipt OCR",
      "input": {
        "image": {
          "$ref": "inputs.receipt_image"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_verify_gstn",
      "category": "connector",
      "provider": "gstn",
      "action": "verify_gstin",
      "capabilityRef": "connector.gstn.verify_gstin",
      "purpose": "Verify vendor GSTIN from the receipt",
      "name": "Verify Vendor GSTIN",
      "input": {
        "gstin": {
          "$ref": "steps.step_ocr.output.vendor_gstin"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_categorize",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "categorize_expense",
      "capabilityRef": "ai_agent.repkate_ai.categorize_expense",
      "purpose": "Auto-categorize expense: travel, meals, supplies, utilities, etc.",
      "name": "AI Expense Categorization",
      "input": {
        "vendor": {
          "$ref": "steps.step_ocr.output.vendor_name"
        },
        "items": {
          "$ref": "steps.step_ocr.output.line_items"
        },
        "amount": {
          "$ref": "steps.step_ocr.output.total_amount"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_human_review",
      "category": "human",
      "kind": "human",
      "purpose": "Employee reviews extracted data, corrects if needed, and submits for approval",
      "name": "Employee Review",
      "input": {
        "vendor_name": {
          "$ref": "steps.step_ocr.output.vendor_name"
        },
        "vendor_gstin": {
          "$ref": "steps.step_ocr.output.vendor_gstin"
        },
        "invoice_number": {
          "$ref": "steps.step_ocr.output.invoice_number"
        },
        "invoice_date": {
          "$ref": "steps.step_ocr.output.invoice_date"
        },
        "total_amount": {
          "$ref": "steps.step_ocr.output.total_amount"
        },
        "cgst": {
          "$ref": "steps.step_ocr.output.cgst"
        },
        "sgst": {
          "$ref": "steps.step_ocr.output.sgst"
        },
        "igst": {
          "$ref": "steps.step_ocr.output.igst"
        },
        "category": {
          "$ref": "steps.step_categorize.output.category"
        },
        "gst_status": {
          "$ref": "steps.step_verify_gstn.output.status"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_manager_approval",
      "category": "human",
      "kind": "human",
      "purpose": "Manager reviews and approves/rejects the expense claim",
      "name": "Manager Approval",
      "input": {
        "employee_id": {
          "$ref": "inputs.employee_id"
        },
        "category": {
          "$ref": "steps.step_categorize.output.category"
        },
        "amount": {
          "$ref": "steps.step_human_review.output.total_amount"
        },
        "vendor": {
          "$ref": "steps.step_human_review.output.vendor_name"
        },
        "gst_details": {
          "gstin": {
            "$ref": "steps.step_human_review.input.vendor_gstin"
          },
          "cgst": {
            "$ref": "steps.step_human_review.input.cgst"
          },
          "sgst": {
            "$ref": "steps.step_human_review.input.sgst"
          },
          "igst": {
            "$ref": "steps.step_human_review.input.igst"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_accounting_entry",
      "category": "connector",
      "provider": "profitbooks",
      "action": "record_expense",
      "capabilityRef": "connector.profitbooks.record_expense",
      "purpose": "Record expense in ProfitBooks with GST breakup",
      "name": "Record in ProfitBooks",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "date": {
          "$ref": "steps.step_human_review.output.invoice_date"
        },
        "category": {
          "$ref": "steps.step_categorize.output.category"
        },
        "amount": {
          "$ref": "steps.step_human_review.output.total_amount"
        },
        "cgst": {
          "$ref": "steps.step_human_review.output.cgst"
        },
        "sgst": {
          "$ref": "steps.step_human_review.output.sgst"
        },
        "igst": {
          "$ref": "steps.step_human_review.output.igst"
        },
        "vendor_name": {
          "$ref": "steps.step_human_review.output.vendor_name"
        },
        "vendor_gstin": {
          "$ref": "steps.step_human_review.output.vendor_gstin"
        },
        "invoice_number": {
          "$ref": "steps.step_human_review.output.invoice_number"
        },
        "receipt_attachment": {
          "$ref": "inputs.receipt_image"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pay_reimbursement",
      "category": "connector",
      "provider": "phonepe",
      "action": "create_order",
      "capabilityRef": "connector.phonepe.create_order",
      "purpose": "Initiate UPI reimbursement payment to employee",
      "name": "Reimburse via PhonePe/UPI",
      "credential_ref": "credential_ref:phonepe",
      "required_refs": [
        "credential_ref:phonepe"
      ],
      "input": {
        "amount": {
          "$ref": "steps.step_human_review.output.total_amount"
        },
        "employee_id": {
          "$ref": "inputs.employee_id"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_notify_employee",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Notify employee that expense is approved and reimbursed",
      "name": "Reimbursement Confirmation",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.employee_whatsapp"
        },
        "body": "Expense Approved & Reimbursed!\n\nAmount: {{$.steps.step_human_review.output.total_amount}}\nCategory: {{$.steps.step_categorize.output.category}}\nVendor: {{$.steps.step_human_review.output.vendor_name}}\nReference: {{$.steps.step_pay_reimbursement.output.transaction_id}}\n\nReimbursed via UPI."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "triggers": [
    {
      "id": "trigger_receipt_upload",
      "capabilityRef": "connector.whatsapp_cloud_api.receive_media",
      "input": {
        "media_type": "image"
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:profitbooks",
      "kind": "credential",
      "provider_ref": "connector_ref:profitbooks",
      "required": true,
      "label": "ProfitBooks Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:phonepe",
      "kind": "credential",
      "provider_ref": "connector_ref:phonepe",
      "required": true,
      "label": "PhonePe Payment Gateway",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "gstn",
    "phonepe",
    "profitbooks",
    "repkate_ai",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_expense_gst_reimbursement",
    "slug": "expense-gst-reimbursement",
    "name": "Expense Reimbursement with GST Reconciliation",
    "description": "Snap receipt \u2192 AI OCR + GSTIN verify \u2192 categorize \u2192 route approval \u2192 record in accounting \u2192 reimburse via UPI.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "payroll",
  "tags": [
    "finance",
    "expense",
    "gst",
    "ocr",
    "reimbursement",
    "upi"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 3,
  "risk_level": "low",
  "human_review_required": true
}
```

## GST Filing Assistant & Document Collector

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_gst_filing_assistant",
  "version": "1.0.0",
  "name": "GST Filing Assistant & Document Collector",
  "inputs": [
    {
      "name": "gstin",
      "type": "string",
      "required": true,
      "label": "GSTIN",
      "description": "Your GST identification number (15 characters)."
    },
    {
      "name": "filing_period",
      "type": "string",
      "required": false,
      "label": "Filing Period",
      "description": "Month to file for (format: YYYY-MM). Defaults to previous month."
    },
    {
      "name": "ca_whatsapp",
      "type": "string",
      "required": true,
      "label": "CA WhatsApp Number",
      "description": "WhatsApp number of your CA for review and approval."
    },
    {
      "name": "gst_portal_username",
      "type": "string",
      "required": false,
      "label": "GST Portal Username",
      "description": "Your GST portal login username (for browser-based filing)."
    }
  ],
  "steps": [
    {
      "id": "step_pull_tally_sales",
      "category": "connector",
      "provider": "tally",
      "action": "gst_summary",
      "capabilityRef": "connector.tally.gst_summary",
      "purpose": "Pull monthly GST sales summary from Tally",
      "name": "Pull Tally GST Sales",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {
        "period": {
          "$ref": "inputs.filing_period"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_tally_purchases",
      "category": "connector",
      "provider": "tally",
      "action": "gst_summary",
      "capabilityRef": "connector.tally.gst_summary",
      "purpose": "Pull monthly GST purchase summary from Tally",
      "name": "Pull Tally GST Purchases",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {
        "period": {
          "$ref": "inputs.filing_period"
        },
        "type": "purchase"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_flipkart",
      "category": "connector",
      "provider": "flipkart",
      "action": "generate_report",
      "capabilityRef": "connector.flipkart.generate_report",
      "purpose": "Pull Flipkart sales report for GST reconciliation",
      "name": "Pull Flipkart Sales Report",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "period": {
          "$ref": "inputs.filing_period"
        },
        "type": "sales"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_meesho",
      "category": "connector",
      "provider": "meesho",
      "action": "list_settlements",
      "capabilityRef": "connector.meesho.list_settlements",
      "purpose": "Pull Meesho settlement data with tax breakup",
      "name": "Pull Meesho Settlements",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "period": {
          "$ref": "inputs.filing_period"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_reconcile",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "reconcile_gst",
      "capabilityRef": "ai_agent.repkate_ai.reconcile_gst",
      "purpose": "AI reconciles Tally vs Marketplace sales, computes GSTR-1 and GSTR-3B",
      "name": "AI GST Reconciliation",
      "input": {
        "gstin": {
          "$ref": "inputs.gstin"
        },
        "period": {
          "$ref": "inputs.filing_period"
        },
        "tally_sales": {
          "$ref": "steps.step_pull_tally_sales.output"
        },
        "tally_purchases": {
          "$ref": "steps.step_pull_tally_purchases.output"
        },
        "flipkart_sales": {
          "$ref": "steps.step_pull_flipkart.output"
        },
        "meesho_sales": {
          "$ref": "steps.step_pull_meesho.output"
        }
      },
      "output": {
        "gstr1_data": {},
        "gstr3b_summary": {},
        "mismatches": [],
        "itc_available": 0,
        "net_tax_payable": 0
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_verify_gstin_public",
      "category": "connector",
      "provider": "gstn",
      "action": "search_taxpayer",
      "capabilityRef": "connector.gstn.search_taxpayer",
      "purpose": "Verify own GSTIN is active and valid before filing",
      "name": "Verify GSTIN Status",
      "input": {
        "gstin": {
          "$ref": "inputs.gstin"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_collect_purchase_invoices",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Request missing purchase invoices from seller",
      "name": "Request Missing Purchase Invoices",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.ca_whatsapp"
        },
        "body": "GST Filing for {{$.inputs.filing_period}}:\n\nMismatches Found:\n{{$.steps.step_ai_reconcile.output.mismatches}}\n\nPlease upload missing purchase invoices via WhatsApp (send image) or confirm to proceed.\n\nReply: PROCEED or UPLOAD"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ca_review",
      "category": "human",
      "kind": "human",
      "purpose": "CA/Accountant reviews GSTR-1 and GSTR-3B drafts before filing",
      "name": "CA Review & Approval",
      "input": {
        "period": {
          "$ref": "inputs.filing_period"
        },
        "gstr1_data": {
          "$ref": "steps.step_ai_reconcile.output.gstr1_data"
        },
        "gstr3b_summary": {
          "$ref": "steps.step_ai_reconcile.output.gstr3b_summary"
        },
        "mismatches": {
          "$ref": "steps.step_ai_reconcile.output.mismatches"
        },
        "itc_available": {
          "$ref": "steps.step_ai_reconcile.output.itc_available"
        },
        "net_tax_payable": {
          "$ref": "steps.step_ai_reconcile.output.net_tax_payable"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_file_gstr1",
      "category": "browser",
      "kind": "browser",
      "provider": "gst_portal",
      "action": "file_gstr1",
      "capabilityRef": "browser.gst_portal.file_gstr1",
      "purpose": "Login to GST portal via browser and file GSTR-1 [BROWSER RUNNER NEEDED] [OTP REQUIRED]",
      "name": "File GSTR-1 on GST Portal",
      "credential_ref": "credential_ref:gst_portal",
      "required_refs": [
        "credential_ref:gst_portal"
      ],
      "input": {
        "username": {
          "$ref": "inputs.gst_portal_username"
        },
        "gstin": {
          "$ref": "inputs.gstin"
        },
        "period": {
          "$ref": "inputs.filing_period"
        },
        "gstr1_json": {
          "$ref": "steps.step_ai_reconcile.output.gstr1_data"
        },
        "requires_otp": true
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_file_gstr3b",
      "category": "browser",
      "kind": "browser",
      "provider": "gst_portal",
      "action": "file_gstr3b",
      "capabilityRef": "browser.gst_portal.file_gstr3b",
      "purpose": "Navigate to GSTR-3B section, fill fields, and submit [BROWSER RUNNER NEEDED]",
      "name": "File GSTR-3B on GST Portal",
      "credential_ref": "credential_ref:gst_portal",
      "required_refs": [
        "credential_ref:gst_portal"
      ],
      "input": {
        "gstr3b_data": {
          "$ref": "steps.step_ai_reconcile.output.gstr3b_summary"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_confirm_filing",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send filing confirmation to seller and CA",
      "name": "Filing Confirmation via WhatsApp",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.ca_whatsapp"
        },
        "body": "GST Filing Complete: {{$.inputs.filing_period}}\n\nGSTR-1: Filed\nGSTR-3B: Filed\nNet Tax Payable: {{$.steps.step_ai_reconcile.output.net_tax_payable}}\nITC Claimed: {{$.steps.step_ai_reconcile.output.itc_available}}\n\nARN: {{$.steps.step_file_gstr3b.output.arn}}\n\nNext filing due: {{$.steps.step_ai_reconcile.output.next_due_date}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_archive",
      "category": "connector",
      "provider": "google_drive",
      "action": "upload_file",
      "capabilityRef": "connector.google_drive.upload_file",
      "purpose": "Archive filed returns and acknowledgment to Google Drive",
      "name": "Archive to Google Drive",
      "credential_ref": "credential_ref:google",
      "required_refs": [
        "credential_ref:google"
      ],
      "input": {
        "folder": "GST/{{$.inputs.filing_period}}/",
        "files": [
          {
            "name": "GSTR-1_Summary.json",
            "content": {
              "$ref": "steps.step_ai_reconcile.output.gstr1_data"
            }
          },
          {
            "name": "GSTR-3B_Summary.json",
            "content": {
              "$ref": "steps.step_ai_reconcile.output.gstr3b_summary"
            }
          },
          {
            "name": "ARN_Acknowledgment.pdf",
            "content": "{{$.steps.step_file_gstr3b.output.arn_pdf}}"
          }
        ]
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:tally",
      "kind": "credential",
      "provider_ref": "connector_ref:tally",
      "required": true,
      "label": "Tally Connection",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:flipkart",
      "kind": "credential",
      "provider_ref": "connector_ref:flipkart",
      "required": false,
      "label": "Flipkart Seller Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:meesho",
      "kind": "credential",
      "provider_ref": "connector_ref:meesho",
      "required": false,
      "label": "Meesho Supplier Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:gst_portal",
      "kind": "credential",
      "provider_ref": "connector_ref:gst_portal",
      "required": true,
      "label": "GST Portal Credentials",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:google",
      "kind": "credential",
      "provider_ref": "connector_ref:google_drive",
      "required": false,
      "label": "Google Drive",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "0 9 5 * *",
    "timezone": "Asia/Kolkata",
    "input_json": {
      "filing_period": ""
    }
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "flipkart",
    "google_drive",
    "gst_portal",
    "gstn",
    "meesho",
    "repkate_ai",
    "tally",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_gst_filing_assistant",
    "slug": "gst-filing-assistant",
    "name": "GST Filing Assistant & Document Collector",
    "description": "Monthly GST: pull Tally + Flipkart + Meesho sales \u2192 AI computes GSTR-1 & GSTR-3B \u2192 CA reviews \u2192 browser files on GST portal (OTP).",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "gst",
  "tags": [
    "gst",
    "tax",
    "compliance",
    "filing",
    "browser",
    "ai"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 10,
  "risk_level": "low",
  "human_review_required": true
}
```

## Hire-to-Retire: Complete Employee Lifecycle

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_hire_to_retire",
  "version": "1.0.0",
  "name": "Hire-to-Retire: Complete Employee Lifecycle",
  "inputs": [
    {
      "name": "trigger_phase",
      "type": "string",
      "required": true,
      "label": "Phase",
      "description": "Which lifecycle phase: hiring, onboarding, payroll, performance, exit"
    },
    {
      "name": "company_name",
      "type": "string",
      "required": true,
      "label": "Company Name",
      "description": "Used in offer letters, welcome messages, communications."
    },
    {
      "name": "hr_whatsapp",
      "type": "string",
      "required": true,
      "label": "HR WhatsApp",
      "description": "WhatsApp number for HR coordinator."
    },
    {
      "name": "accounting_software",
      "type": "string",
      "required": true,
      "label": "Accounting Software",
      "description": "tally or profitbooks"
    }
  ],
  "steps": [
    {
      "id": "step_job_req",
      "category": "human",
      "kind": "human",
      "purpose": "Manager submits job requisition with department, role, budget, justification",
      "name": "Job Requisition",
      "input": {
        "department": "",
        "role": "",
        "experience": "",
        "budget_range": "",
        "justification": ""
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_req_approval",
      "category": "human",
      "kind": "human",
      "purpose": "Department head \u2192 HR \u2192 Finance approval chain for new hire request",
      "name": "Requisition Approval",
      "input": {
        "requisition": {
          "$ref": "steps.step_job_req.input"
        },
        "approval_chain": [
          "department_head",
          "hr",
          "finance"
        ]
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_post_job",
      "category": "connector",
      "provider": "google_sheets",
      "action": "append_rows",
      "capabilityRef": "connector.google_sheets.append_rows",
      "purpose": "Log approved job posting to recruitment tracker",
      "name": "Log Job Posting",
      "input": {
        "sheet_name": "Open Positions",
        "rows": [
          {
            "role": {
              "$ref": "steps.step_job_req.input.role"
            },
            "department": {
              "$ref": "steps.step_job_req.input.department"
            },
            "status": "approved"
          }
        ]
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_screen",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "screen_resumes",
      "capabilityRef": "ai_agent.repkate_ai.screen_resumes",
      "purpose": "AI screens incoming resumes against job description, ranks candidates",
      "name": "AI Resume Screening",
      "input": {
        "job_description": {
          "role": {
            "$ref": "steps.step_job_req.input.role"
          },
          "department": {
            "$ref": "steps.step_job_req.input.department"
          },
          "experience": {
            "$ref": "steps.step_job_req.input.experience"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_schedule_interviews",
      "category": "connector",
      "provider": "google_calendar",
      "action": "create_event",
      "capabilityRef": "connector.google_calendar.create_event",
      "purpose": "Auto-schedule interviews for shortlisted candidates and interviewers",
      "name": "Schedule Interviews",
      "input": {
        "candidates": {
          "$ref": "steps.step_ai_screen.output.shortlisted"
        },
        "duration_minutes": 45
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_collect_feedback",
      "category": "human",
      "kind": "human",
      "purpose": "Interviewers submit feedback after each interview",
      "name": "Interview Feedback",
      "input": {
        "candidate": {
          "$ref": "steps.step_schedule_interviews.output.candidate"
        },
        "ratings": [
          "technical",
          "communication",
          "culture_fit"
        ],
        "recommendation": ""
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_offer_approval",
      "category": "human",
      "kind": "human",
      "purpose": "Selected candidate \u2192 HR drafts offer \u2192 department head + finance approve compensation",
      "name": "Offer Approval",
      "input": {
        "candidate": {
          "$ref": "steps.step_collect_feedback.output.selected"
        },
        "compensation": {
          "$ref": "steps.step_collect_feedback.output.recommended_ctc"
        },
        "feedback_summary": {
          "$ref": "steps.step_ai_screen.output.candidate_scorecard"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_send_offer",
      "category": "connector",
      "provider": "gmail",
      "action": "send_email",
      "capabilityRef": "connector.gmail.send_email",
      "purpose": "Send offer letter via email \u2014 RepKate uses platform email (no user creds needed)",
      "name": "Send Offer Letter",
      "input": {
        "to": {
          "$ref": "steps.step_offer_approval.output.candidate.email"
        },
        "subject": "Offer of Employment - {{$.inputs.company_name}}",
        "body": "Dear {{$.steps.step_offer_approval.output.candidate.name}},\n\nWe are pleased to offer you the position of {{$.steps.step_job_req.output.role}} at {{$.inputs.company_name}}.\n\nCompensation: {{$.steps.step_offer_approval.output.compensation}}\n\nPlease review the attached offer letter and respond within 7 days.\n\nBest regards,\nHR Team, {{$.inputs.company_name}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_it_provisioning",
      "category": "connector",
      "provider": "google_workspace",
      "action": "create_user",
      "capabilityRef": "connector.google_workspace.create_user",
      "purpose": "Create email account and add to company groups",
      "name": "IT Account Creation",
      "input": {
        "name": {
          "$ref": "steps.step_offer_approval.output.candidate.name"
        },
        "department": {
          "$ref": "steps.step_job_req.output.department"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_onboarding_welcome",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_template_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_template_message",
      "purpose": "Send welcome message with document collection link \u2014 uses RepKate platform WhatsApp",
      "name": "Welcome & Document Collection",
      "input": {
        "to": {
          "$ref": "steps.step_offer_approval.output.candidate.phone"
        },
        "template": "onboarding_welcome",
        "parameters": {
          "name": {
            "$ref": "steps.step_offer_approval.input.candidate.name"
          },
          "company": {
            "$ref": "inputs.company_name"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_document_verification",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "verify_documents",
      "capabilityRef": "ai_agent.repkate_ai.verify_documents",
      "purpose": "AI verifies uploaded Aadhaar, PAN, degree certificates",
      "name": "AI Document Verification",
      "input": {
        "employee_name": {
          "$ref": "steps.step_offer_approval.output.candidate.name"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_payroll_setup",
      "category": "connector",
      "provider": "tally",
      "action": "ledger_statement",
      "capabilityRef": "connector.tally.ledger_statement",
      "purpose": "Create employee master record + salary structure in Tally",
      "name": "Setup Payroll in Tally",
      "input": {
        "employee": {
          "name": {
            "$ref": "steps.step_offer_approval.input.candidate.name"
          },
          "department": {
            "$ref": "steps.step_job_req.input.department"
          },
          "salary": {
            "$ref": "steps.step_offer_approval.input.compensation"
          },
          "bank_details": {
            "$ref": "steps.step_document_verification.output.bank_account"
          },
          "pan": {
            "$ref": "steps.step_document_verification.output.pan"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_first_week_setup",
      "category": "connector",
      "provider": "google_calendar",
      "action": "create_event",
      "capabilityRef": "connector.google_calendar.create_event",
      "purpose": "Create orientation meeting, team intros, manager 1:1, training sessions",
      "name": "Schedule First Week",
      "input": {
        "events": [
          {
            "title": "Orientation - {{$.steps.step_offer_approval.output.candidate.name}}",
            "day": 1,
            "duration": 60
          },
          {
            "title": "Team Introduction",
            "day": 1,
            "duration": 30
          },
          {
            "title": "Manager 1:1",
            "day": 2,
            "duration": 30
          },
          {
            "title": "Tools & Systems Training",
            "day": 2,
            "duration": 60
          }
        ]
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_monthly_payroll",
      "category": "connector",
      "provider": "tally",
      "action": "profit_and_loss",
      "capabilityRef": "connector.tally.profit_and_loss",
      "purpose": "Monthly salary processing \u2014 compute basic + HRA + allowances - deductions",
      "name": "Monthly Salary Processing",
      "input": {
        "month": "current",
        "employee_id": {
          "$ref": "steps.step_payroll_setup.output.employee_id"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_payslip",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_template_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_template_message",
      "purpose": "Send payslip PDF to employee via WhatsApp \u2014 RepKate platform creds",
      "name": "Send Payslip",
      "input": {
        "to": {
          "$ref": "steps.step_offer_approval.output.candidate.phone"
        },
        "template": "monthly_payslip",
        "parameters": {
          "name": {
            "$ref": "steps.step_offer_approval.input.candidate.name"
          },
          "month": {
            "$ref": "steps.step_monthly_payroll.input.month"
          },
          "payslip_url": {
            "$ref": "steps.step_monthly_payroll.output.payslip_pdf"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_quarterly_review",
      "category": "human",
      "kind": "human",
      "purpose": "Quarterly performance review: self-eval \u2192 manager eval \u2192 compile",
      "name": "Quarterly Performance Review",
      "input": {
        "employee": {
          "$ref": "steps.step_offer_approval.output.candidate.name"
        },
        "quarter": "current",
        "self_eval": {},
        "manager_eval": {}
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_exit_flow",
      "category": "human",
      "kind": "human",
      "purpose": "Resignation accepted \u2192 KT checklist \u2192 asset return \u2192 access revoke \u2192 F&F settlement",
      "name": "Employee Exit Flow",
      "input": {
        "employee": {
          "$ref": "steps.step_offer_approval.output.candidate.name"
        },
        "last_working_day": "",
        "reason": ""
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_fnf_settlement",
      "category": "connector",
      "provider": "tally",
      "action": "profit_and_loss",
      "capabilityRef": "connector.tally.profit_and_loss",
      "purpose": "Calculate F&F: pending salary + leave encashment - notice pay - deductions",
      "name": "F&F Settlement Calculation",
      "input": {
        "employee_id": {
          "$ref": "steps.step_payroll_setup.output.employee_id"
        },
        "last_working_day": {
          "$ref": "steps.step_exit_flow.output.last_working_day"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_exit_survey",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_template_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_template_message",
      "purpose": "Send exit interview survey and F&F statement \u2014 RepKate platform WhatsApp",
      "name": "Exit Survey & F&F",
      "input": {
        "to": {
          "$ref": "steps.step_offer_approval.output.candidate.phone"
        },
        "template": "exit_survey",
        "parameters": {
          "name": {
            "$ref": "steps.step_offer_approval.input.candidate.name"
          },
          "fnf_amount": {
            "$ref": "steps.step_fnf_settlement.output.fnf_amount"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:tally",
      "kind": "credential",
      "provider_ref": "connector_ref:tally",
      "required": false,
      "label": "Tally Connection",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:recruitment_sheet",
      "kind": "profile",
      "required": false,
      "label": "Recruitment Tracker Sheet ID",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:interviewers",
      "kind": "profile",
      "required": false,
      "label": "Interview Panel List",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:doc_upload_url",
      "kind": "profile",
      "required": false,
      "label": "Document Upload Portal URL",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:exit_survey_url",
      "kind": "profile",
      "required": false,
      "label": "Exit Survey Form URL",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "gmail",
    "google_calendar",
    "google_sheets",
    "google_workspace",
    "repkate_ai",
    "tally",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_hire_to_retire",
    "slug": "hire-to-retire-employee-lifecycle",
    "name": "Hire-to-Retire: Complete Employee Lifecycle",
    "description": "Job req \u2192 AI resume screen \u2192 interviews \u2192 offer \u2192 onboarding \u2192 IT provisioning \u2192 payroll setup \u2192 performance reviews \u2192 F&F settlement.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "payroll",
  "tags": [
    "hr",
    "hiring",
    "onboarding",
    "payroll",
    "performance",
    "exit"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 10,
  "risk_level": "low",
  "human_review_required": true
}
```

## Multi-Source Inventory Sync & Smart Insights

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_inventory_sync_insights",
  "version": "1.0.0",
  "name": "Multi-Source Inventory Sync & Smart Insights",
  "inputs": [
    {
      "name": "sync_platforms",
      "type": "json",
      "required": true,
      "label": "Platforms to Sync",
      "description": "Select ecommerce platforms to sync inventory from."
    },
    {
      "name": "sync_frequency",
      "type": "string",
      "required": false,
      "label": "Sync Frequency",
      "description": "Cron expression or preset: hourly, every_3h, every_6h, daily"
    },
    {
      "name": "seller_whatsapp",
      "type": "string",
      "required": true,
      "label": "Seller WhatsApp Number",
      "description": "WhatsApp number to send alerts to (with country code, e.g. 919876543210)"
    },
    {
      "name": "restock_threshold_days",
      "type": "number",
      "required": false,
      "label": "Restock Alert Threshold (days)",
      "description": "Alert when stock will run out within this many days."
    },
    {
      "name": "dead_stock_threshold_days",
      "type": "number",
      "required": false,
      "label": "Dead Stock Threshold (days)",
      "description": "Flag products with no sales in this many days."
    }
  ],
  "steps": [
    {
      "id": "step_pull_flipkart",
      "category": "connector",
      "provider": "flipkart",
      "action": "get_listing",
      "capabilityRef": "connector.flipkart.get_listing",
      "purpose": "Pull current inventory from Flipkart",
      "name": "Pull Flipkart Inventory",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "listing_ids": "ALL"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_meesho",
      "category": "connector",
      "provider": "meesho",
      "action": "get_inventory",
      "capabilityRef": "connector.meesho.get_inventory",
      "purpose": "Pull current inventory from Meesho",
      "name": "Pull Meesho Inventory",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "product_ids": "ALL"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_amazon",
      "category": "connector",
      "provider": "amazon_sp_api",
      "action": "get_inventory",
      "capabilityRef": "connector.amazon_sp_api.get_inventory",
      "purpose": "Pull current inventory from Amazon [CUSTOM CONNECTOR NEEDED]",
      "name": "Pull Amazon Inventory",
      "credential_ref": "credential_ref:amazon_sp_api",
      "required_refs": [
        "credential_ref:amazon_sp_api"
      ],
      "input": {
        "skus": "ALL"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_shopify",
      "category": "connector",
      "provider": "shopify",
      "action": "list_products",
      "capabilityRef": "connector.shopify.list_products",
      "purpose": "Pull current inventory from Shopify [CUSTOM CONNECTOR NEEDED]",
      "name": "Pull Shopify Inventory",
      "credential_ref": "credential_ref:shopify",
      "required_refs": [
        "credential_ref:shopify"
      ],
      "input": {
        "status": "active"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_merge_normalize",
      "category": "connector",
      "provider": "jsonata",
      "action": "apply",
      "capabilityRef": "connector.jsonata.apply",
      "purpose": "Merge and normalize inventory data from all platforms into unified format",
      "name": "Merge & Normalize Inventory",
      "input": {
        "expression": "$merge([$.flipkart.inventory, $.meesho.inventory, $.amazon.inventory, $.shopify.inventory]).{sku: sku, name: name, category: category, total_stock: $sum([flipkart_stock, meesho_stock, amazon_stock, shopify_stock]), prices: [flipkart_price, meesho_price, amazon_price, shopify_price], platforms: $keys($.{stock: $})}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_sync_tally",
      "category": "connector",
      "provider": "tally",
      "action": "stock_summary",
      "capabilityRef": "connector.tally.stock_summary",
      "purpose": "Pull Tally stock data for reconciliation",
      "name": "Pull Tally Stock",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_analysis",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "analyze_inventory",
      "capabilityRef": "ai_agent.repkate_ai.analyze_inventory",
      "purpose": "AI analyzes inventory data: fast movers, slow movers, dead stock, price alerts, stockout risks",
      "name": "AI Inventory Analysis",
      "input": {
        "inventory_data": {
          "$ref": "steps.step_merge_normalize.output"
        },
        "tally_data": {
          "$ref": "steps.step_sync_tally.output"
        },
        "sales_history_days": 90,
        "restock_threshold_days": {
          "$ref": "inputs.restock_threshold_days"
        },
        "dead_stock_threshold_days": {
          "$ref": "inputs.dead_stock_threshold_days"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_alerts",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send inventory alerts and insights to seller via WhatsApp",
      "name": "WhatsApp Inventory Alert",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.seller_whatsapp"
        },
        "body": "Inventory Alert\n\nFast Movers: {{$.steps.step_ai_analysis.output.fast_movers_count}}\nNeed Restock: {{$.steps.step_ai_analysis.output.restock_alerts}}\nPrice Alerts: {{$.steps.step_ai_analysis.output.price_alerts}}\nDead Stock: {{$.steps.step_ai_analysis.output.dead_stock_summary}}\n\nTap for full report."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_generate_po",
      "category": "connector",
      "provider": "profitbooks",
      "action": "create_invoice",
      "capabilityRef": "connector.profitbooks.create_invoice",
      "purpose": "Optionally create purchase orders for restock items",
      "name": "Generate Purchase Orders",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "items": {
          "$ref": "steps.step_ai_analysis.output.restock_recommendations"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_log_sheet",
      "category": "connector",
      "provider": "google_sheets",
      "action": "append_rows",
      "capabilityRef": "connector.google_sheets.append_rows",
      "purpose": "Log inventory snapshot to Google Sheets for historical tracking",
      "name": "Log to Inventory Sheet",
      "credential_ref": "credential_ref:google",
      "required_refs": [
        "credential_ref:google"
      ],
      "input": {
        "sheet_name": "Inventory Log",
        "rows": {
          "$ref": "steps.step_merge_normalize.output"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:flipkart",
      "kind": "credential",
      "provider_ref": "connector_ref:flipkart",
      "required": false,
      "label": "Flipkart Seller Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:meesho",
      "kind": "credential",
      "provider_ref": "connector_ref:meesho",
      "required": false,
      "label": "Meesho Supplier Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:amazon_sp_api",
      "kind": "credential",
      "provider_ref": "connector_ref:amazon_sp_api",
      "required": false,
      "label": "Amazon Seller Central",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:shopify",
      "kind": "credential",
      "provider_ref": "connector_ref:shopify",
      "required": false,
      "label": "Shopify Store",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:tally",
      "kind": "credential",
      "provider_ref": "connector_ref:tally",
      "required": false,
      "label": "Tally Connection",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:profitbooks",
      "kind": "credential",
      "provider_ref": "connector_ref:profitbooks",
      "required": false,
      "label": "ProfitBooks Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:google",
      "kind": "credential",
      "provider_ref": "connector_ref:google_sheets",
      "required": false,
      "label": "Google Account",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:inventory_sheet_id",
      "kind": "profile",
      "required": false,
      "label": "Inventory Google Sheet ID",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "0 */3 * * *",
    "timezone": "Asia/Kolkata",
    "input_json": {
      "sync_platforms": [
        "flipkart",
        "meesho",
        "amazon",
        "shopify"
      ]
    }
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "amazon_sp_api",
    "flipkart",
    "google_sheets",
    "jsonata",
    "meesho",
    "profitbooks",
    "repkate_ai",
    "shopify",
    "tally",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_inventory_sync_insights",
    "slug": "inventory-sync-smart-insights",
    "name": "Multi-Source Inventory Sync & Smart Insights",
    "description": "Sync inventory from Flipkart, Meesho, Amazon, Shopify \u2192 AI analyzes fast/slow movers, stockout risks, dead stock, recommends actions.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "marketplace",
  "tags": [
    "ecommerce",
    "inventory",
    "analytics",
    "ai",
    "sync"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 3,
  "risk_level": "low",
  "human_review_required": false
}
```

## Lead Capture → Qualification → Assignment Pipeline

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_lead_pipeline",
  "version": "1.0.0",
  "name": "Lead Capture \u2192 Qualification \u2192 Assignment Pipeline",
  "inputs": [
    {
      "name": "lead_sources",
      "type": "json",
      "required": true,
      "label": "Lead Sources",
      "description": "Where leads come from: website_form, whatsapp, facebook_ads, google_ads, gmb"
    },
    {
      "name": "hot_lead_threshold",
      "type": "number",
      "required": false,
      "label": "Hot Lead Score Threshold"
    },
    {
      "name": "sales_rep_whatsapp",
      "type": "string",
      "required": true,
      "label": "Sales Rep WhatsApp",
      "description": "WhatsApp to send hot leads to."
    }
  ],
  "steps": [
    {
      "id": "step_capture_lead",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "receive_message",
      "capabilityRef": "connector.whatsapp_cloud_api.receive_message",
      "purpose": "Capture lead from WhatsApp inquiry",
      "name": "Capture WhatsApp Lead",
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_deduplicate",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "deduplicate_lead",
      "capabilityRef": "ai_agent.repkate_ai.deduplicate_lead",
      "purpose": "AI checks if lead already exists in system (phone, email, name match)",
      "name": "AI Deduplication",
      "input": {
        "lead": {
          "phone": {
            "$ref": "steps.step_capture_lead.output.sender_phone"
          },
          "name": {
            "$ref": "steps.step_capture_lead.output.sender_name"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_enrich_lead",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "score_lead",
      "capabilityRef": "ai_agent.repkate_ai.score_lead",
      "purpose": "AI scores lead: budget, timeline, authority, need, source quality",
      "name": "AI Lead Scoring",
      "input": {
        "lead": {
          "$ref": "steps.step_capture_lead.output"
        },
        "source": "whatsapp"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_hot_lead_alert",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send hot lead alert to sales rep via WhatsApp \u2014 RepKate platform creds",
      "name": "Hot Lead Alert to Sales Rep",
      "input": {
        "to": {
          "$ref": "inputs.sales_rep_whatsapp"
        },
        "body": "HOT LEAD!\n\nName: {{$.steps.step_capture_lead.output.sender_name}}\nPhone: {{$.steps.step_capture_lead.output.sender_phone}}\nScore: {{$.steps.step_enrich_lead.output.score}}/100\nInterest: {{$.steps.step_enrich_lead.output.interest}}\n\nMessage: {{$.steps.step_capture_lead.output.message}}\n\nFollow up NOW!"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_warm_lead_nurture",
      "category": "connector",
      "provider": "gmail",
      "action": "send_email",
      "capabilityRef": "connector.gmail.send_email",
      "purpose": "Send nurturing email sequence for warm leads \u2014 RepKate platform email",
      "name": "Warm Lead Nurture Email",
      "input": {
        "to": {
          "$ref": "steps.step_capture_lead.output.sender_email"
        },
        "subject": "Thanks for reaching out!",
        "body": "Hi {{$.steps.step_capture_lead.output.sender_name}},\n\nThanks for your interest! We noticed you inquired about {{$.steps.step_enrich_lead.output.interest}}.\n\nHere's more info: \n\nFeel free to reply with any questions.\n\nBest regards,"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_followup_task",
      "category": "connector",
      "provider": "google_sheets",
      "action": "append_rows",
      "capabilityRef": "connector.google_sheets.append_rows",
      "purpose": "Create follow-up task for warm leads (Day 3, Day 7 check-in)",
      "name": "Create Follow-Up Tasks",
      "input": {
        "sheet_name": "Follow-Up Tasks",
        "rows": [
          {
            "lead_name": {
              "$ref": "steps.step_capture_lead.output.sender_name"
            },
            "phone": {
              "$ref": "steps.step_capture_lead.output.sender_phone"
            },
            "score": {
              "$ref": "steps.step_enrich_lead.output.score"
            },
            "interest": {
              "$ref": "steps.step_enrich_lead.output.interest"
            },
            "source": "whatsapp",
            "status": "warm",
            "next_action": "Follow-up Day 3"
          }
        ]
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_log_lead",
      "category": "connector",
      "provider": "google_sheets",
      "action": "append_rows",
      "capabilityRef": "connector.google_sheets.append_rows",
      "purpose": "Log all leads to master leads sheet for analytics",
      "name": "Log to Master Leads Sheet",
      "input": {
        "sheet_name": "All Leads",
        "rows": [
          {
            "name": {
              "$ref": "steps.step_capture_lead.output.sender_name"
            },
            "phone": {
              "$ref": "steps.step_capture_lead.output.sender_phone"
            },
            "score": {
              "$ref": "steps.step_enrich_lead.output.score"
            },
            "interest": {
              "$ref": "steps.step_enrich_lead.output.interest"
            },
            "source": "whatsapp",
            "route": {
              "$ref": "steps.step_route_lead.output.route"
            }
          }
        ]
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "triggers": [
    {
      "id": "trigger_whatsapp_lead",
      "capabilityRef": "connector.whatsapp_cloud_api.receive_message",
      "input": {}
    }
  ],
  "requirements": [
    {
      "ref": "profile_ref:existing_leads",
      "kind": "profile",
      "required": false,
      "label": "Existing Leads Database",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:leads_sheet_id",
      "kind": "profile",
      "required": true,
      "label": "Leads Google Sheet ID",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:business_name",
      "kind": "profile",
      "required": true,
      "label": "Business Name",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:product_info_link",
      "kind": "profile",
      "required": false,
      "label": "Product/Service Info Link",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "gmail",
    "google_sheets",
    "repkate_ai",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_lead_pipeline",
    "slug": "lead-capture-qualification-pipeline",
    "name": "Lead Capture \u2192 Qualification \u2192 Assignment Pipeline",
    "description": "WhatsApp lead \u2192 AI deduplication + scoring \u2192 hot leads alert sales rep instantly \u2192 warm leads get nurturing sequence \u2192 cold go to newsletter.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "utility",
  "tags": [
    "sales",
    "lead",
    "qualification",
    "scoring",
    "whatsapp"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 3,
  "risk_level": "low",
  "human_review_required": false
}
```

## Leave & Attendance → Payroll Auto-Integration

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_leave_attendance",
  "version": "1.0.0",
  "name": "Leave & Attendance \u2192 Payroll Auto-Integration",
  "inputs": [
    {
      "name": "employee_id",
      "type": "string",
      "required": true,
      "label": "Employee ID",
      "description": "Employee requesting leave."
    },
    {
      "name": "leave_type",
      "type": "string",
      "required": true,
      "label": "Leave Type",
      "description": "Sick, Casual, Earned, etc."
    },
    {
      "name": "start_date",
      "type": "string",
      "required": true,
      "label": "Start Date",
      "description": "Leave start date (YYYY-MM-DD)."
    },
    {
      "name": "end_date",
      "type": "string",
      "required": true,
      "label": "End Date",
      "description": "Leave end date (YYYY-MM-DD)."
    },
    {
      "name": "reason",
      "type": "string",
      "required": false,
      "label": "Reason",
      "description": "Optional reason for leave."
    },
    {
      "name": "accounting_software",
      "type": "string",
      "required": true,
      "label": "Accounting Software",
      "description": "tally or profitbooks"
    }
  ],
  "steps": [
    {
      "id": "step_check_balance",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "check_leave_balance",
      "capabilityRef": "ai_agent.repkate_ai.check_leave_balance",
      "purpose": "Check remaining leave balance for employee and leave type",
      "name": "Check Leave Balance",
      "input": {
        "employee_id": {
          "$ref": "inputs.employee_id"
        },
        "leave_type": {
          "$ref": "inputs.leave_type"
        },
        "start_date": {
          "$ref": "inputs.start_date"
        },
        "end_date": {
          "$ref": "inputs.end_date"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_check_coverage",
      "category": "connector",
      "provider": "google_calendar",
      "action": "check_availability",
      "capabilityRef": "connector.google_calendar.check_availability",
      "purpose": "Check team coverage \u2014 are enough team members available?",
      "name": "Check Team Coverage",
      "credential_ref": "credential_ref:google",
      "required_refs": [
        "credential_ref:google"
      ],
      "input": {
        "dates": [
          {
            "$ref": "inputs.start_date"
          },
          {
            "$ref": "inputs.end_date"
          }
        ],
        "department": {
          "$ref": "steps.step_check_balance.output.department"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_manager_approval",
      "category": "human",
      "kind": "human",
      "purpose": "Manager reviews and approves/rejects leave request",
      "name": "Manager Approval",
      "input": {
        "employee_id": {
          "$ref": "inputs.employee_id"
        },
        "employee_name": {
          "$ref": "steps.step_check_balance.output.employee_name"
        },
        "leave_type": {
          "$ref": "inputs.leave_type"
        },
        "dates": [
          {
            "$ref": "inputs.start_date"
          },
          {
            "$ref": "inputs.end_date"
          }
        ],
        "duration_days": {
          "$ref": "steps.step_check_balance.output.duration_days"
        },
        "remaining_balance": {
          "$ref": "steps.step_check_balance.output.remaining_balance"
        },
        "team_coverage_ok": {
          "$ref": "steps.step_check_coverage.output.coverage_ok"
        },
        "reason": {
          "$ref": "inputs.reason"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_block_calendar",
      "category": "connector",
      "provider": "google_calendar",
      "action": "create_event",
      "capabilityRef": "connector.google_calendar.create_event",
      "purpose": "Block employee calendar for leave period",
      "name": "Block Calendar (Leave)",
      "credential_ref": "credential_ref:google",
      "required_refs": [
        "credential_ref:google"
      ],
      "input": {
        "start": {
          "$ref": "inputs.start_date"
        },
        "end": {
          "$ref": "inputs.end_date"
        },
        "title": "On Leave - {{$.inputs.leave_type}}",
        "description": {
          "$ref": "inputs.reason"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_update_balance",
      "category": "connector",
      "provider": "google_sheets",
      "action": "update_cell",
      "capabilityRef": "connector.google_sheets.update_cell",
      "purpose": "Deduct leave days from employee balance in attendance sheet",
      "name": "Update Leave Balance",
      "credential_ref": "credential_ref:google",
      "required_refs": [
        "credential_ref:google"
      ],
      "input": {
        "sheet_name": "Leave Balance",
        "employee_id": {
          "$ref": "inputs.employee_id"
        },
        "leave_type": {
          "$ref": "inputs.leave_type"
        },
        "new_balance": {
          "$ref": "steps.step_check_balance.output.remaining_balance"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_notify_employee",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Notify employee that leave is approved",
      "name": "Leave Approved Notification",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "steps.step_check_balance.output.employee_whatsapp"
        },
        "body": "Leave Approved!\n\nDates: {{$.inputs.start_date}} to {{$.inputs.end_date}}\nType: {{$.inputs.leave_type}}\nDuration: {{$.steps.step_check_balance.output.duration_days}} days\nRemaining: {{$.steps.step_check_balance.output.remaining_balance}} days"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_notify_rejected",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Notify employee that leave was rejected",
      "name": "Leave Rejected Notification",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "steps.step_check_balance.output.employee_whatsapp"
        },
        "body": "Your leave request for {{$.inputs.start_date}} to {{$.inputs.end_date}} was not approved. Please contact your manager for details."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_monthly_payroll",
      "category": "connector",
      "provider": "tally",
      "action": "ledger_statement",
      "capabilityRef": "connector.tally.ledger_statement",
      "purpose": "Month-end: auto-update payroll for LOP (Loss of Pay) based on attendance",
      "name": "Month-End Payroll Update",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {
        "month": "current",
        "employee_id": {
          "$ref": "inputs.employee_id"
        },
        "lop_days": {
          "$ref": "steps.step_update_balance.output.lop_days_this_month"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:google",
      "kind": "credential",
      "provider_ref": "connector_ref:google_calendar",
      "required": true,
      "label": "Google Calendar",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:tally",
      "kind": "credential",
      "provider_ref": "connector_ref:tally",
      "required": false,
      "label": "Tally Connection",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:attendance_sheet_id",
      "kind": "profile",
      "required": true,
      "label": "Attendance Google Sheet ID",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "google_calendar",
    "google_sheets",
    "repkate_ai",
    "tally",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_leave_attendance",
    "slug": "leave-attendance-payroll",
    "name": "Leave & Attendance \u2192 Payroll Auto-Integration",
    "description": "Employee requests leave \u2192 auto-check balance + coverage \u2192 manager approves \u2192 block calendar \u2192 month-end LOP auto-deducted in Tally.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "payroll",
  "tags": [
    "hr",
    "leave",
    "attendance",
    "payroll",
    "tally"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 3,
  "risk_level": "low",
  "human_review_required": true
}
```

## Daily Business Command Center

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_morning_brief",
  "version": "1.0.0",
  "name": "Daily Business Command Center (Owner's Morning Brief)",
  "inputs": [
    {
      "name": "owner_whatsapp",
      "type": "string",
      "required": true,
      "label": "Owner WhatsApp Number",
      "description": "WhatsApp number to deliver the morning brief (with country code)."
    },
    {
      "name": "brief_time",
      "type": "string",
      "required": false,
      "label": "Brief Delivery Time",
      "description": "Time to deliver brief (HH:MM, 24hr format). Default 08:00."
    },
    {
      "name": "include_platforms",
      "type": "json",
      "required": false,
      "label": "Sales Platforms to Include"
    }
  ],
  "steps": [
    {
      "id": "step_pull_flipkart_sales",
      "category": "connector",
      "provider": "flipkart",
      "action": "get_report",
      "capabilityRef": "connector.flipkart.get_report",
      "purpose": "Pull yesterday's Flipkart sales",
      "name": "Flipkart Yesterday Sales",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "period": "yesterday"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_meesho_sales",
      "category": "connector",
      "provider": "meesho",
      "action": "list_orders",
      "capabilityRef": "connector.meesho.list_orders",
      "purpose": "Pull yesterday's Meesho orders",
      "name": "Meesho Yesterday Orders",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "date": "yesterday"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_shipments",
      "category": "connector",
      "provider": "shiprocket",
      "action": "track_shipments",
      "capabilityRef": "connector.shiprocket.track_shipments",
      "purpose": "Pull all active shipment statuses",
      "name": "Active Shipment Statuses",
      "credential_ref": "credential_ref:shiprocket",
      "required_refs": [
        "credential_ref:shiprocket"
      ],
      "input": {
        "status": "active"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_financials",
      "category": "connector",
      "provider": "tally",
      "action": "balance_sheet",
      "capabilityRef": "connector.tally.balance_sheet",
      "purpose": "Pull current financial position from Tally",
      "name": "Financial Position",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {
        "as_of": "today"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_payables",
      "category": "connector",
      "provider": "tally",
      "action": "payables",
      "capabilityRef": "connector.tally.payables",
      "purpose": "Pull outstanding payables (what you owe vendors)",
      "name": "Outstanding Payables",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_receivables",
      "category": "connector",
      "provider": "tally",
      "action": "receivables",
      "capabilityRef": "connector.tally.receivables",
      "purpose": "Pull outstanding receivables (what customers owe you)",
      "name": "Outstanding Receivables",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_calendar",
      "category": "connector",
      "provider": "google_calendar",
      "action": "list_events",
      "capabilityRef": "connector.google_calendar.list_events",
      "purpose": "Pull today's calendar events",
      "name": "Today's Calendar",
      "credential_ref": "credential_ref:google",
      "required_refs": [
        "credential_ref:google"
      ],
      "input": {
        "date": "today"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_brief",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "generate_morning_brief",
      "capabilityRef": "ai_agent.repkate_ai.generate_morning_brief",
      "purpose": "AI synthesizes all pulled data into a natural language morning brief",
      "name": "AI Generate Morning Brief",
      "input": {
        "flipkart_sales": {
          "$ref": "steps.step_pull_flipkart_sales.output"
        },
        "meesho_sales": {
          "$ref": "steps.step_pull_meesho_sales.output"
        },
        "shipments": {
          "$ref": "steps.step_pull_shipments.output"
        },
        "financials": {
          "$ref": "steps.step_pull_financials.output"
        },
        "payables": {
          "$ref": "steps.step_pull_payables.output"
        },
        "receivables": {
          "$ref": "steps.step_pull_receivables.output"
        },
        "calendar": {
          "$ref": "steps.step_pull_calendar.output"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_deliver_brief",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Deliver the morning brief to the owner's WhatsApp",
      "name": "WhatsApp Morning Brief",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.owner_whatsapp"
        },
        "body": {
          "$ref": "steps.step_ai_brief.output.brief_text"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:flipkart",
      "kind": "credential",
      "provider_ref": "connector_ref:flipkart",
      "required": false,
      "label": "Flipkart Seller Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:meesho",
      "kind": "credential",
      "provider_ref": "connector_ref:meesho",
      "required": false,
      "label": "Meesho Supplier Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:shiprocket",
      "kind": "credential",
      "provider_ref": "connector_ref:shiprocket",
      "required": false,
      "label": "Shiprocket Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:tally",
      "kind": "credential",
      "provider_ref": "connector_ref:tally",
      "required": true,
      "label": "Tally Connection",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:google",
      "kind": "credential",
      "provider_ref": "connector_ref:google_calendar",
      "required": false,
      "label": "Google Calendar",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "0 8 * * *",
    "timezone": "Asia/Kolkata",
    "input_json": {
      "include_platforms": [
        "flipkart",
        "meesho"
      ]
    }
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  },
  "output": {
    "yesterday_sales": "{{$.steps.step_ai_brief.output.total_sales}}",
    "alerts_count": "{{$.steps.step_ai_brief.output.alerts_count}}"
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "flipkart",
    "google_calendar",
    "meesho",
    "repkate_ai",
    "shiprocket",
    "tally",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_morning_brief",
    "slug": "morning-brief-command-center",
    "name": "Daily Business Command Center",
    "description": "Every morning: yesterday's sales + shipments + financials + calendar \u2192 AI synthesizes into WhatsApp brief with alerts.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "utility",
  "tags": [
    "analytics",
    "reporting",
    "daily",
    "ai",
    "whatsapp"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 3,
  "risk_level": "low",
  "human_review_required": false
}
```

## NPS & Customer Feedback → Action Loop

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_nps_feedback_loop",
  "version": "1.0.0",
  "name": "NPS & Customer Feedback \u2192 Action Loop",
  "inputs": [
    {
      "name": "survey_delay_days",
      "type": "number",
      "required": false,
      "label": "Survey Delay (Days After Delivery)"
    },
    {
      "name": "business_name",
      "type": "string",
      "required": true,
      "label": "Business Name"
    },
    {
      "name": "owner_whatsapp",
      "type": "string",
      "required": true,
      "label": "Owner WhatsApp",
      "description": "For detractor alerts."
    }
  ],
  "steps": [
    {
      "id": "step_wait_delivery",
      "category": "connector",
      "provider": "shiprocket",
      "action": "track_shipment",
      "capabilityRef": "connector.shiprocket.track_shipment",
      "purpose": "Monitor shipment status, trigger survey after delivery",
      "name": "Monitor Delivery",
      "credential_ref": "credential_ref:shiprocket",
      "required_refs": [
        "credential_ref:shiprocket"
      ],
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_nps_survey",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_template_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_template_message",
      "purpose": "Send NPS survey via WhatsApp \u2014 RepKate platform creds",
      "name": "Send NPS Survey",
      "input": {
        "to": {
          "$ref": "steps.step_wait_delivery.output.customer_phone"
        },
        "template": "nps_survey",
        "parameters": {
          "customer_name": {
            "$ref": "steps.step_wait_delivery.output.customer_name"
          },
          "product": {
            "$ref": "steps.step_wait_delivery.output.product_name"
          },
          "business_name": {
            "$ref": "inputs.business_name"
          }
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_analyze_response",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "analyze_nps",
      "capabilityRef": "ai_agent.repkate_ai.analyze_nps",
      "purpose": "Categorize response: promoter (9-10), passive (7-8), detractor (1-6)",
      "name": "Categorize NPS Response",
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_request_review",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Ask promoter for public review \u2014 RepKate platform WhatsApp",
      "name": "Request Google Review",
      "input": {
        "to": {
          "$ref": "steps.step_wait_delivery.output.customer_phone"
        },
        "body": "Thank you for the wonderful feedback! Would you mind leaving us a review on Google? It helps small businesses like ours.\n\nReview:"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_passive_followup",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Thank passive and ask what could be better \u2014 RepKate platform WhatsApp",
      "name": "Passive Follow-Up",
      "input": {
        "to": {
          "$ref": "steps.step_wait_delivery.output.customer_phone"
        },
        "body": "Thank you for your feedback! Is there anything we could have done better? Your input helps us improve."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_detractor_alert",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Alert owner about detractor for immediate action \u2014 RepKate platform WhatsApp",
      "name": "Detractor Alert to Owner",
      "input": {
        "to": {
          "$ref": "inputs.owner_whatsapp"
        },
        "body": "URGENT: Detractor Alert!\n\nCustomer: {{$.steps.step_wait_delivery.output.customer_name}}\nRating: {{$.steps.step_analyze_response.output.rating}}/10\nFeedback: {{$.steps.step_analyze_response.output.feedback_text}}\nOrder: #{{$.steps.step_wait_delivery.output.order_id}}\n\nPlease contact them ASAP."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_log_nps",
      "category": "connector",
      "provider": "google_sheets",
      "action": "append_rows",
      "capabilityRef": "connector.google_sheets.append_rows",
      "purpose": "Log all NPS responses to Google Sheets for monthly analysis",
      "name": "Log NPS to Sheet",
      "input": {
        "sheet_name": "NPS Responses",
        "rows": [
          {
            "customer": {
              "$ref": "steps.step_wait_delivery.output.customer_name"
            },
            "rating": {
              "$ref": "steps.step_analyze_response.output.rating"
            },
            "category": {
              "$ref": "steps.step_analyze_response.output.category"
            },
            "feedback": {
              "$ref": "steps.step_analyze_response.output.feedback_text"
            }
          }
        ]
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "triggers": [
    {
      "id": "trigger_delivery",
      "capabilityRef": "connector.shiprocket.webhook_delivered",
      "input": {}
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:shiprocket",
      "kind": "credential",
      "provider_ref": "connector_ref:shiprocket",
      "required": true,
      "label": "Shiprocket Account",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:review_link",
      "kind": "profile",
      "required": false,
      "label": "Google Review Link",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:nps_sheet_id",
      "kind": "profile",
      "required": false,
      "label": "NPS Tracking Sheet",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "google_sheets",
    "repkate_ai",
    "shiprocket",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_nps_feedback_loop",
    "slug": "nps-customer-feedback-loop",
    "name": "NPS & Customer Feedback \u2192 Action Loop",
    "description": "Post-delivery NPS survey \u2192 promoters get Google review link \u2192 detractors alert owner \u2192 passive gets improvement ask \u2192 all logged.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "utility",
  "tags": [
    "nps",
    "feedback",
    "customer",
    "reviews",
    "whatsapp"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 3,
  "risk_level": "low",
  "human_review_required": false
}
```

## Order → Shipment → Customer Notification

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_order_to_delivery",
  "version": "1.0.0",
  "name": "Order \u2192 Shipment \u2192 Customer Notification (End-to-End)",
  "inputs": [
    {
      "name": "order_sources",
      "type": "json",
      "required": true,
      "label": "Order Sources",
      "description": "Platforms to monitor for new orders."
    },
    {
      "name": "shipping_provider",
      "type": "string",
      "required": true,
      "label": "Shipping Provider",
      "description": "shiprocket or delhivery"
    },
    {
      "name": "pickup_address_pincode",
      "type": "string",
      "required": true,
      "label": "Pickup Pin Code",
      "description": "Pin code of your warehouse/pickup location."
    },
    {
      "name": "auto_accept_returns",
      "type": "boolean",
      "required": false,
      "label": "Auto-Accept Returns",
      "description": "Automatically accept return requests within policy."
    }
  ],
  "steps": [
    {
      "id": "step_flipkart_orders",
      "category": "connector",
      "provider": "flipkart",
      "action": "search_shipments",
      "capabilityRef": "connector.flipkart.search_shipments",
      "purpose": "Fetch new orders from Flipkart",
      "name": "Fetch Flipkart Orders",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "status": "APPROVED"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_meesho_orders",
      "category": "connector",
      "provider": "meesho",
      "action": "list_orders",
      "capabilityRef": "connector.meesho.list_orders",
      "purpose": "Fetch new orders from Meesho",
      "name": "Fetch Meesho Orders",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "status": "CREATED"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_amazon_orders",
      "category": "connector",
      "provider": "amazon_sp_api",
      "action": "list_orders",
      "capabilityRef": "connector.amazon_sp_api.list_orders",
      "purpose": "Fetch new orders from Amazon [CUSTOM CONNECTOR NEEDED]",
      "name": "Fetch Amazon Orders",
      "credential_ref": "credential_ref:amazon_sp_api",
      "required_refs": [
        "credential_ref:amazon_sp_api"
      ],
      "input": {
        "status": "UNSHIPPED"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_check_serviceability",
      "category": "connector",
      "provider": "shiprocket",
      "action": "check_serviceability",
      "capabilityRef": "connector.shiprocket.check_serviceability",
      "purpose": "Check if destination pin code is serviceable",
      "name": "Check Serviceability",
      "credential_ref": "credential_ref:shiprocket",
      "required_refs": [
        "credential_ref:shiprocket"
      ],
      "input": {
        "pickup_pincode": {
          "$ref": "inputs.pickup_address_pincode"
        },
        "delivery_pincode": {
          "$ref": "steps.step_flipkart_orders.output.delivery_pincode"
        },
        "weight": 0.5,
        "cod": {
          "$ref": "steps.step_flipkart_orders.output.payment_mode"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_create_shipment",
      "category": "connector",
      "provider": "shiprocket",
      "action": "create_order",
      "capabilityRef": "connector.shiprocket.create_order",
      "purpose": "Create shipment in Shiprocket",
      "name": "Create Shiprocket Order",
      "credential_ref": "credential_ref:shiprocket",
      "required_refs": [
        "credential_ref:shiprocket"
      ],
      "input": {
        "order_id": {
          "$ref": "steps.step_flipkart_orders.output.order_id"
        },
        "customer_name": {
          "$ref": "steps.step_flipkart_orders.output.customer_name"
        },
        "customer_address": {
          "$ref": "steps.step_flipkart_orders.output.shipping_address"
        },
        "customer_phone": {
          "$ref": "steps.step_flipkart_orders.output.customer_phone"
        },
        "order_items": {
          "$ref": "steps.step_flipkart_orders.output.items"
        },
        "payment_method": {
          "$ref": "steps.step_flipkart_orders.output.payment_mode"
        },
        "order_total": {
          "$ref": "steps.step_flipkart_orders.output.order_value"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_generate_label",
      "category": "connector",
      "provider": "shiprocket",
      "action": "generate_label",
      "capabilityRef": "connector.shiprocket.generate_label",
      "purpose": "Generate shipping label and AWB number",
      "name": "Generate Shipping Label",
      "credential_ref": "credential_ref:shiprocket",
      "required_refs": [
        "credential_ref:shiprocket"
      ],
      "input": {
        "shipment_id": {
          "$ref": "steps.step_create_shipment.output.shipment_id"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_notify_shipped",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Notify customer that order has been shipped",
      "name": "Shipment Notification to Customer",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "steps.step_flipkart_orders.output.customer_phone"
        },
        "body": "Hi {{$.steps.step_flipkart_orders.output.customer_name}}, your order #{{$.steps.step_flipkart_orders.output.order_id}} has been shipped!\n\nTracking: {{$.steps.step_generate_label.output.tracking_number}}\nExpected delivery: {{$.steps.step_create_shipment.output.estimated_delivery}}\n\nTrack here: {{$.steps.step_generate_label.output.tracking_url}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_update_platform",
      "category": "connector",
      "provider": "flipkart",
      "action": "dispatch_shipment",
      "capabilityRef": "connector.flipkart.dispatch_shipment",
      "purpose": "Update order status on Flipkart with tracking info",
      "name": "Update Flipkart Order Status",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "shipment_id": {
          "$ref": "steps.step_flipkart_orders.output.shipment_id"
        },
        "tracking_number": {
          "$ref": "steps.step_generate_label.output.tracking_number"
        },
        "courier": {
          "$ref": "inputs.shipping_provider"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_wait_delivery",
      "category": "human",
      "kind": "human",
      "purpose": "Wait for delivery confirmation from tracking webhook \u2014 this step represents the async wait phase",
      "name": "Await Delivery",
      "input": {
        "tracking_number": {
          "$ref": "steps.step_generate_label.output.tracking_number"
        },
        "customer_phone": {
          "$ref": "steps.step_flipkart_orders.output.customer_phone"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_delivery_notification",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Notify customer on delivery",
      "name": "Delivery Confirmation",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "steps.step_wait_delivery.output.customer_phone"
        },
        "body": "Your order has been delivered! Enjoy your purchase.\n\nIf you loved it, please leave a review \u2014 it helps small businesses like us."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_request_review",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Request review 24 hours after delivery",
      "name": "Request Review",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "steps.step_wait_delivery.output.customer_phone"
        },
        "body": "Hope you're enjoying your purchase! Would you mind leaving a quick review? It helps other customers too.\n\nReview:"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:flipkart",
      "kind": "credential",
      "provider_ref": "connector_ref:flipkart",
      "required": false,
      "label": "Flipkart Seller Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:meesho",
      "kind": "credential",
      "provider_ref": "connector_ref:meesho",
      "required": false,
      "label": "Meesho Supplier Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:amazon_sp_api",
      "kind": "credential",
      "provider_ref": "connector_ref:amazon_sp_api",
      "required": false,
      "label": "Amazon Seller Central",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:shiprocket",
      "kind": "credential",
      "provider_ref": "connector_ref:shiprocket",
      "required": true,
      "label": "Shiprocket Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "*/30 * * * *",
    "timezone": "Asia/Kolkata",
    "input_json": {
      "order_sources": [
        "flipkart",
        "meesho"
      ],
      "shipping_provider": "shiprocket"
    }
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "amazon_sp_api",
    "flipkart",
    "meesho",
    "shiprocket",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_order_to_delivery",
    "slug": "order-to-delivery-notification",
    "name": "Order \u2192 Shipment \u2192 Customer Notification",
    "description": "New order detected \u2192 auto-create shipment via Shiprocket \u2192 notify customer on WhatsApp at every stage \u2192 request review after delivery.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "marketplace",
  "tags": [
    "ecommerce",
    "logistics",
    "shipping",
    "customer",
    "whatsapp"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 5,
  "risk_level": "low",
  "human_review_required": false
}
```

## Payment Reconciliation (Multi-UPI → Tally)

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_payment_reconciliation",
  "version": "1.0.0",
  "name": "Payment Reconciliation (Multi-UPI + Bank \u2192 Tally)",
  "inputs": [
    {
      "name": "upi_apps",
      "type": "json",
      "required": true,
      "label": "UPI Payment Apps",
      "description": "UPI payment gateways you use."
    },
    {
      "name": "seller_whatsapp",
      "type": "string",
      "required": true,
      "label": "Seller WhatsApp",
      "description": "WhatsApp number for alerts and exception handling."
    },
    {
      "name": "accounting_software",
      "type": "string",
      "required": true,
      "label": "Accounting Software",
      "description": "tally or profitbooks"
    },
    {
      "name": "match_tolerance_percent",
      "type": "number",
      "required": false,
      "label": "Match Tolerance %",
      "description": "Percentage variance allowed for auto-matching payments to invoices."
    }
  ],
  "steps": [
    {
      "id": "step_pull_phonepe",
      "category": "connector",
      "provider": "phonepe",
      "action": "check_status",
      "capabilityRef": "connector.phonepe.check_status",
      "purpose": "Pull recent PhonePe transactions",
      "name": "Pull PhonePe Payments",
      "credential_ref": "credential_ref:phonepe",
      "required_refs": [
        "credential_ref:phonepe"
      ],
      "input": {
        "hours": 24
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_paytm",
      "category": "connector",
      "provider": "paytm",
      "action": "check_status",
      "capabilityRef": "connector.paytm.check_status",
      "purpose": "Pull recent Paytm transactions",
      "name": "Pull Paytm Payments",
      "credential_ref": "credential_ref:paytm",
      "required_refs": [
        "credential_ref:paytm"
      ],
      "input": {
        "hours": 24
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_bharatpe",
      "category": "connector",
      "provider": "bharatpe",
      "action": "list_transactions",
      "capabilityRef": "connector.bharatpe.list_transactions",
      "purpose": "Pull recent BharatPe transactions",
      "name": "Pull BharatPe Payments",
      "credential_ref": "credential_ref:bharatpe",
      "required_refs": [
        "credential_ref:bharatpe"
      ],
      "input": {
        "hours": 24
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_bank",
      "category": "browser",
      "kind": "browser",
      "provider": "bank_portal",
      "action": "download_statement",
      "capabilityRef": "browser.bank_portal.download_statement",
      "purpose": "Download latest bank statement [BROWSER RUNNER NEEDED] [OTP NEEDED]",
      "name": "Download Bank Statement",
      "credential_ref": "credential_ref:bank",
      "required_refs": [
        "credential_ref:bank"
      ],
      "input": {
        "period": "last_24h",
        "requires_otp": true
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_receivables",
      "category": "connector",
      "provider": "tally",
      "action": "receivables",
      "capabilityRef": "connector.tally.receivables",
      "purpose": "Pull pending receivables / unpaid invoices from Tally",
      "name": "Pull Pending Receivables",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_profitbooks_receivables",
      "category": "connector",
      "provider": "profitbooks",
      "action": "list_invoices",
      "capabilityRef": "connector.profitbooks.list_invoices",
      "purpose": "Pull unpaid invoices from ProfitBooks",
      "name": "Pull Unpaid Invoices",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "status": "unpaid"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_match",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "match_payments",
      "capabilityRef": "ai_agent.repkate_ai.match_payments",
      "purpose": "AI fuzzy-matches payments to invoices by amount, customer name, date",
      "name": "AI Payment Matching",
      "input": {
        "payments": {
          "phonepe": {
            "$ref": "steps.step_pull_phonepe.output.transactions"
          },
          "paytm": {
            "$ref": "steps.step_pull_paytm.output.transactions"
          },
          "bharatpe": {
            "$ref": "steps.step_pull_bharatpe.output.transactions"
          }
        },
        "invoices": {
          "tally": {
            "$ref": "steps.step_pull_receivables.output"
          },
          "profitbooks": {
            "$ref": "steps.step_pull_profitbooks_receivables.output"
          }
        },
        "match_tolerance_percent": {
          "$ref": "inputs.match_tolerance_percent"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_record_matched_tally",
      "category": "connector",
      "provider": "tally",
      "action": "ledger_statement",
      "capabilityRef": "connector.tally.ledger_statement",
      "purpose": "Record matched payments as receipt vouchers in Tally",
      "name": "Record Matched Payments in Tally",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {
        "matched_payments": {
          "$ref": "steps.step_ai_match.output.matched"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_record_matched_profitbooks",
      "category": "connector",
      "provider": "profitbooks",
      "action": "record_payment",
      "capabilityRef": "connector.profitbooks.record_payment",
      "purpose": "Mark matched invoices as paid in ProfitBooks",
      "name": "Record Payments in ProfitBooks",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "matched_payments": {
          "$ref": "steps.step_ai_match.output.matched"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_receipts",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send payment receipts to customers for matched payments",
      "name": "Send Payment Receipts",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "steps.step_ai_match.output.matched_customers"
        },
        "body": "Payment received: {amount} for Invoice #{inv}.\nThank you for your payment!"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_exception_alert",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Alert seller about unmatched/orphan payments and partial payments",
      "name": "Exception Alert to Seller",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "to": {
          "$ref": "inputs.seller_whatsapp"
        },
        "body": "Payment Reconciliation Summary:\n\nMatched: {{$.steps.step_ai_match.output.matched_count}} payments ({{$.steps.step_ai_match.output.matched_amount}})\n\nNeeds Attention:\n{{$.steps.step_ai_match.output.exceptions}}\n\nTap to review & fix."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_human_review_exceptions",
      "category": "human",
      "kind": "human",
      "purpose": "Seller manually matches orphan payments or flags them for follow-up",
      "name": "Review Unmatched Payments",
      "input": {
        "exceptions": {
          "$ref": "steps.step_ai_match.output.exceptions"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:phonepe",
      "kind": "credential",
      "provider_ref": "connector_ref:phonepe",
      "required": false,
      "label": "PhonePe Business",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:paytm",
      "kind": "credential",
      "provider_ref": "connector_ref:paytm",
      "required": false,
      "label": "Paytm Business",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:bharatpe",
      "kind": "credential",
      "provider_ref": "connector_ref:bharatpe",
      "required": false,
      "label": "BharatPe Business",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:tally",
      "kind": "credential",
      "provider_ref": "connector_ref:tally",
      "required": false,
      "label": "Tally Connection",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:profitbooks",
      "kind": "credential",
      "provider_ref": "connector_ref:profitbooks",
      "required": false,
      "label": "ProfitBooks Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "0,30 9-21 * * *",
    "timezone": "Asia/Kolkata",
    "input_json": {
      "upi_apps": [
        "phonepe",
        "paytm",
        "bharatpe"
      ],
      "accounting_software": "tally"
    }
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "bank_portal",
    "bharatpe",
    "paytm",
    "phonepe",
    "profitbooks",
    "repkate_ai",
    "tally",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_payment_reconciliation",
    "slug": "payment-reconciliation-upi-tally",
    "name": "Payment Reconciliation (Multi-UPI \u2192 Tally)",
    "description": "Pull PhonePe + Paytm + BharatPe payments \u2192 AI matches to invoices \u2192 auto-record matched \u2192 alert for orphan payments.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "banking",
  "tags": [
    "finance",
    "reconciliation",
    "upi",
    "phonepe",
    "paytm",
    "bharatpe",
    "tally"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 4,
  "risk_level": "low",
  "human_review_required": true
}
```

## Product Listing Creator & Multi-Channel Publisher

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_product_listing_publisher",
  "version": "1.0.0",
  "name": "Product Listing Creator & Multi-Channel Publisher",
  "inputs": [
    {
      "name": "product_images",
      "type": "json",
      "required": true,
      "label": "Product Images",
      "description": "Upload product images (front, back, label, packaging). First image used as primary."
    },
    {
      "name": "seller_notes",
      "type": "string",
      "required": false,
      "label": "Seller Notes",
      "description": "Any additional info: cost price, brand, material, special features, etc."
    },
    {
      "name": "target_platforms",
      "type": "json",
      "required": true,
      "label": "Target Platforms",
      "description": "Select which platforms to publish to."
    }
  ],
  "steps": [
    {
      "id": "step_ai_vision",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "analyze_product_image",
      "capabilityRef": "ai_agent.repkate_ai.analyze_product_image",
      "purpose": "Analyze product image and generate structured catalog data",
      "name": "AI Product Image Analysis",
      "input": {
        "images": {
          "$ref": "inputs.product_images"
        },
        "notes": {
          "$ref": "inputs.seller_notes"
        },
        "output_format": "product_catalog"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_pricing",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "research_pricing",
      "capabilityRef": "ai_agent.repkate_ai.research_pricing",
      "purpose": "Research competitor pricing and suggest optimal price",
      "name": "AI Pricing Research",
      "input": {
        "product_title": {
          "$ref": "steps.step_ai_vision.output.title"
        },
        "product_category": {
          "$ref": "steps.step_ai_vision.output.category"
        },
        "cost_price": {
          "$ref": "inputs.seller_notes"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_human_review",
      "category": "human",
      "kind": "human",
      "purpose": "Seller reviews and edits AI-generated listing before publishing",
      "name": "Review & Edit Listing",
      "input": {
        "title": {
          "$ref": "steps.step_ai_vision.output.title"
        },
        "description_short": {
          "$ref": "steps.step_ai_vision.output.description_short"
        },
        "description_long": {
          "$ref": "steps.step_ai_vision.output.description_long"
        },
        "bullet_points": {
          "$ref": "steps.step_ai_vision.output.bullet_points"
        },
        "category": {
          "$ref": "steps.step_ai_vision.output.category"
        },
        "attributes": {
          "$ref": "steps.step_ai_vision.output.attributes"
        },
        "suggested_mrp": {
          "$ref": "steps.step_ai_pricing.output.suggested_mrp"
        },
        "suggested_selling_price": {
          "$ref": "steps.step_ai_pricing.output.suggested_selling_price"
        },
        "competitor_prices": {
          "$ref": "steps.step_ai_pricing.output.competitor_prices"
        },
        "target_platforms": {
          "$ref": "inputs.target_platforms"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_flipkart_publish",
      "category": "connector",
      "provider": "flipkart",
      "action": "update_listing",
      "capabilityRef": "connector.flipkart.update_listing",
      "purpose": "Publish/update product listing on Flipkart",
      "name": "Publish to Flipkart",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "product_id": {
          "$ref": "steps.step_human_review.output.listing.flipkart_product_id"
        },
        "title": {
          "$ref": "steps.step_human_review.output.listing.title"
        },
        "description": {
          "$ref": "steps.step_human_review.output.listing.description_long"
        },
        "mrp": {
          "$ref": "steps.step_human_review.output.listing.mrp"
        },
        "selling_price": {
          "$ref": "steps.step_human_review.output.listing.selling_price"
        },
        "stock": {
          "$ref": "steps.step_human_review.output.listing.initial_stock"
        },
        "category": {
          "$ref": "steps.step_ai_vision.output.categories.flipkart"
        },
        "images": {
          "$ref": "inputs.product_images"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_meesho_publish",
      "category": "connector",
      "provider": "meesho",
      "action": "create_product",
      "capabilityRef": "connector.meesho.create_product",
      "purpose": "Publish product listing on Meesho",
      "name": "Publish to Meesho",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "product_name": {
          "$ref": "steps.step_human_review.output.listing.title"
        },
        "description": {
          "$ref": "steps.step_human_review.output.listing.description_long"
        },
        "category": {
          "$ref": "steps.step_ai_vision.output.categories.meesho"
        },
        "price": {
          "$ref": "steps.step_human_review.output.listing.selling_price"
        },
        "stock": {
          "$ref": "steps.step_human_review.output.listing.initial_stock"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_meesho_images",
      "category": "connector",
      "provider": "meesho",
      "action": "upload_product_images",
      "capabilityRef": "connector.meesho.upload_product_images",
      "purpose": "Upload product images to Meesho listing",
      "name": "Upload Meesho Images",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "product_id": {
          "$ref": "steps.step_meesho_publish.output.product_id"
        },
        "images": {
          "$ref": "inputs.product_images"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_meesho_inventory",
      "category": "connector",
      "provider": "meesho",
      "action": "update_inventory",
      "capabilityRef": "connector.meesho.update_inventory",
      "purpose": "Set initial stock on Meesho",
      "name": "Set Meesho Inventory",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "product_id": {
          "$ref": "steps.step_meesho_publish.output.product_id"
        },
        "quantity": {
          "$ref": "steps.step_human_review.output.listing.initial_stock"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_amazon_publish",
      "category": "connector",
      "provider": "amazon_sp_api",
      "action": "create_listing",
      "capabilityRef": "connector.amazon_sp_api.create_listing",
      "purpose": "Publish product on Amazon Seller Central [CUSTOM CONNECTOR NEEDED]",
      "name": "Publish to Amazon",
      "credential_ref": "credential_ref:amazon_sp_api",
      "required_refs": [
        "credential_ref:amazon_sp_api"
      ],
      "input": {
        "title": {
          "$ref": "steps.step_human_review.output.listing.title"
        },
        "bullet_points": {
          "$ref": "steps.step_ai_vision.output.bullet_points"
        },
        "description": {
          "$ref": "steps.step_human_review.output.listing.description_long"
        },
        "price": {
          "$ref": "steps.step_human_review.output.listing.selling_price"
        },
        "quantity": {
          "$ref": "steps.step_human_review.output.listing.initial_stock"
        },
        "category": {
          "$ref": "steps.step_ai_vision.output.categories.amazon"
        },
        "images": {
          "$ref": "inputs.product_images"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_shopify_publish",
      "category": "connector",
      "provider": "shopify",
      "action": "create_product",
      "capabilityRef": "connector.shopify.create_product",
      "purpose": "Publish product on Shopify store [CUSTOM CONNECTOR NEEDED]",
      "name": "Publish to Shopify",
      "credential_ref": "credential_ref:shopify",
      "required_refs": [
        "credential_ref:shopify"
      ],
      "input": {
        "title": {
          "$ref": "steps.step_human_review.output.listing.title"
        },
        "body_html": {
          "$ref": "steps.step_human_review.output.listing.description_long"
        },
        "price": {
          "$ref": "steps.step_human_review.output.listing.selling_price"
        },
        "inventory_quantity": {
          "$ref": "steps.step_human_review.output.listing.initial_stock"
        },
        "images": {
          "$ref": "inputs.product_images"
        },
        "tags": {
          "$ref": "steps.step_ai_vision.output.keywords"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_confirm",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send WhatsApp confirmation to seller with all listing URLs",
      "name": "Confirmation via WhatsApp",
      "credential_ref": "credential_ref:whatsapp",
      "required_refs": [
        "credential_ref:whatsapp"
      ],
      "input": {
        "body": "Product Published: {{$.steps.step_human_review.output.listing.title}}\nFlipkart: {{$.steps.step_flipkart_publish.output.listing_url}}\nMeesho: {{$.steps.step_meesho_publish.output.product_id}}\nAmazon: {{$.steps.step_amazon_publish.output.asin}}\nShopify: {{$.steps.step_shopify_publish.output.product_url}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:flipkart",
      "kind": "credential",
      "provider_ref": "connector_ref:flipkart",
      "required": false,
      "label": "Flipkart Seller Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:meesho",
      "kind": "credential",
      "provider_ref": "connector_ref:meesho",
      "required": false,
      "label": "Meesho Supplier Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:amazon_sp_api",
      "kind": "credential",
      "provider_ref": "connector_ref:amazon_sp_api",
      "required": false,
      "label": "Amazon Seller Central",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:shopify",
      "kind": "credential",
      "provider_ref": "connector_ref:shopify",
      "required": false,
      "label": "Shopify Store",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:whatsapp",
      "kind": "credential",
      "provider_ref": "connector_ref:whatsapp",
      "required": true,
      "label": "WhatsApp Business API",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:seller",
      "kind": "profile",
      "required": true,
      "label": "Seller Profile",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  },
  "output": {
    "flipkart_listing_id": "{{$.steps.step_flipkart_publish.output.listing_id}}",
    "meesho_product_id": "{{$.steps.step_meesho_publish.output.product_id}}",
    "amazon_asin": "{{$.steps.step_amazon_publish.output.asin}}",
    "shopify_product_id": "{{$.steps.step_shopify_publish.output.product_id}}"
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "amazon_sp_api",
    "flipkart",
    "meesho",
    "repkate_ai",
    "shopify",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_product_listing_publisher",
    "slug": "product-listing-multi-channel-publisher",
    "name": "Product Listing Creator & Multi-Channel Publisher",
    "description": "Upload a product image \u2192 AI generates catalog + pricing \u2192 review \u2192 publish to Flipkart, Meesho, Amazon, Shopify simultaneously.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "marketplace",
  "tags": [
    "ecommerce",
    "catalog",
    "flipkart",
    "meesho",
    "ai",
    "multi-channel"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 5,
  "risk_level": "low",
  "human_review_required": true
}
```

## Product Performance Analytics & Recommendation Engine

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_product_performance_analytics",
  "version": "1.0.0",
  "name": "Product Performance Analytics & Recommendation Engine",
  "inputs": [
    {
      "name": "analysis_period_days",
      "type": "number",
      "required": false,
      "label": "Analysis Period (Days)",
      "description": "How many days of sales history to analyze."
    },
    {
      "name": "seller_whatsapp",
      "type": "string",
      "required": true,
      "label": "Seller WhatsApp",
      "description": "WhatsApp number for weekly report delivery."
    },
    {
      "name": "include_platforms",
      "type": "json",
      "required": false,
      "label": "Platforms to Analyze"
    }
  ],
  "steps": [
    {
      "id": "step_pull_flipkart_orders",
      "category": "connector",
      "provider": "flipkart",
      "action": "get_report",
      "capabilityRef": "connector.flipkart.get_report",
      "purpose": "Pull Flipkart order history for analysis period",
      "name": "Pull Flipkart Orders",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "period_days": {
          "$ref": "inputs.analysis_period_days"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_meesho_orders",
      "category": "connector",
      "provider": "meesho",
      "action": "list_orders",
      "capabilityRef": "connector.meesho.list_orders",
      "purpose": "Pull Meesho order history",
      "name": "Pull Meesho Orders",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "period_days": {
          "$ref": "inputs.analysis_period_days"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_meesho_settlements",
      "category": "connector",
      "provider": "meesho",
      "action": "list_settlements",
      "capabilityRef": "connector.meesho.list_settlements",
      "purpose": "Pull Meesho settlement data for revenue + return analysis",
      "name": "Pull Meesho Settlements",
      "credential_ref": "credential_ref:meesho",
      "required_refs": [
        "credential_ref:meesho"
      ],
      "input": {
        "period_days": {
          "$ref": "inputs.analysis_period_days"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_pull_flipkart_returns",
      "category": "connector",
      "provider": "flipkart",
      "action": "list_returns",
      "capabilityRef": "connector.flipkart.list_returns",
      "purpose": "Pull Flipkart return data",
      "name": "Pull Flipkart Returns",
      "credential_ref": "credential_ref:flipkart",
      "required_refs": [
        "credential_ref:flipkart"
      ],
      "input": {
        "period_days": {
          "$ref": "inputs.analysis_period_days"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_analyze",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "analyze_product_performance",
      "capabilityRef": "ai_agent.repkate_ai.analyze_product_performance",
      "purpose": "AI segments products: rising stars, steady, declining, dead weight. Generates root cause + recommendations.",
      "name": "AI Product Analysis",
      "input": {
        "sales_data": {
          "flipkart": {
            "$ref": "steps.step_pull_flipkart_orders.output"
          },
          "meesho": {
            "$ref": "steps.step_pull_meesho_orders.output"
          }
        },
        "settlement_data": {
          "meesho": {
            "$ref": "steps.step_pull_meesho_settlements.output"
          }
        },
        "returns_data": {
          "flipkart": {
            "$ref": "steps.step_pull_flipkart_returns.output"
          }
        },
        "period_days": {
          "$ref": "inputs.analysis_period_days"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_bundles",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "suggest_bundles",
      "capabilityRef": "ai_agent.repkate_ai.suggest_bundles",
      "purpose": "AI finds cross-sell patterns and suggests product bundles",
      "name": "AI Bundle Recommendations",
      "input": {
        "sales_data": {
          "$ref": "steps.step_pull_flipkart_orders.output"
        },
        "product_segments": {
          "$ref": "steps.step_ai_analyze.output.product_segments"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_deliver_report",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Deliver weekly product performance report via WhatsApp \u2014 RepKate platform creds",
      "name": "Weekly Product Report",
      "input": {
        "to": {
          "$ref": "inputs.seller_whatsapp"
        },
        "body": "{{$.steps.step_ai_analyze.output.report_summary}}\n\n{{$.steps.step_ai_bundles.output.bundle_summary}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_log_sheet",
      "category": "connector",
      "provider": "google_sheets",
      "action": "append_rows",
      "capabilityRef": "connector.google_sheets.append_rows",
      "purpose": "Log product rankings and recommendations to Google Sheets",
      "name": "Log to Product Analytics Sheet",
      "input": {
        "sheet_name": "Product Rankings",
        "rows": {
          "$ref": "steps.step_ai_analyze.output.product_rankings"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:flipkart",
      "kind": "credential",
      "provider_ref": "connector_ref:flipkart",
      "required": true,
      "label": "Flipkart Seller Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:meesho",
      "kind": "credential",
      "provider_ref": "connector_ref:meesho",
      "required": true,
      "label": "Meesho Supplier Account",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:analytics_sheet_id",
      "kind": "profile",
      "required": false,
      "label": "Product Analytics Google Sheet",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "0 22 * * 0",
    "timezone": "Asia/Kolkata"
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "flipkart",
    "google_sheets",
    "meesho",
    "repkate_ai",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_product_performance_analytics",
    "slug": "product-performance-analytics",
    "name": "Product Performance Analytics & Recommendation Engine",
    "description": "AI analyzes 90-day sales \u2192 segments products (rising/steady/declining/dead) \u2192 root cause analysis \u2192 specific recommendations + bundles.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "marketplace",
  "tags": [
    "ecommerce",
    "analytics",
    "ai",
    "product",
    "recommendations"
  ],
  "is_featured": true,
  "expected_runtime_minutes": 3,
  "risk_level": "low",
  "human_review_required": false
}
```

## TDS Deduction & Filing Assistant

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_tds_assistant",
  "version": "1.0.0",
  "name": "TDS Deduction & Filing Assistant",
  "inputs": [
    {
      "name": "tan_number",
      "type": "string",
      "required": true,
      "label": "TAN Number",
      "description": "Tax Deduction Account Number."
    },
    {
      "name": "ca_whatsapp",
      "type": "string",
      "required": true,
      "label": "CA WhatsApp",
      "description": "WhatsApp number of your CA for review."
    },
    {
      "name": "accounting_software",
      "type": "string",
      "required": true,
      "label": "Accounting Software"
    }
  ],
  "steps": [
    {
      "id": "step_detect_payment",
      "category": "connector",
      "provider": "tally",
      "action": "tds_summary",
      "capabilityRef": "connector.tally.tds_summary",
      "purpose": "Pull recent vendor payments from Tally that require TDS",
      "name": "Pull TDS-Liable Payments",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {
        "period": "previous_month"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_check_tds",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "check_tds_applicability",
      "capabilityRef": "ai_agent.repkate_ai.check_tds_applicability",
      "purpose": "AI checks TDS applicability: which section, what rate, any exemptions",
      "name": "AI TDS Applicability Check",
      "input": {
        "payments": {
          "$ref": "steps.step_detect_payment.output"
        },
        "tan": {
          "$ref": "inputs.tan_number"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_compute_tds",
      "category": "connector",
      "provider": "tally",
      "action": "tds_summary",
      "capabilityRef": "connector.tally.tds_summary",
      "purpose": "Compute TDS amounts, generate challan, record in Tally",
      "name": "Record TDS in Tally",
      "credential_ref": "credential_ref:tally",
      "required_refs": [
        "credential_ref:tally"
      ],
      "input": {
        "tds_applicable": {
          "$ref": "steps.step_ai_check_tds.output.tds_items"
        },
        "tan": {
          "$ref": "inputs.tan_number"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_verify_pan",
      "category": "connector",
      "provider": "traces",
      "action": "verify_pan",
      "capabilityRef": "connector.traces.verify_pan",
      "purpose": "Validate deductee PAN before generating TDS certificate",
      "name": "Verify Deductee PAN",
      "input": {
        "pan": {
          "$ref": "steps.step_ai_check_tds.output.pan_list"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_generate_return",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "generate_tds_return",
      "capabilityRef": "ai_agent.repkate_ai.generate_tds_return",
      "purpose": "AI generates 26Q/24Q TDS return draft from Tally data",
      "name": "Generate TDS Return Draft",
      "input": {
        "tds_data": {
          "$ref": "steps.step_compute_tds.output"
        },
        "tan": {
          "$ref": "inputs.tan_number"
        },
        "period": "previous_quarter"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ca_review",
      "category": "human",
      "kind": "human",
      "purpose": "CA reviews TDS return draft before filing",
      "name": "CA Review & Approve",
      "input": {
        "return_draft": {
          "$ref": "steps.step_generate_return.output"
        },
        "tan": {
          "$ref": "inputs.tan_number"
        },
        "period": "previous_quarter"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_alert_deadline",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Alert CA and business owner about upcoming TDS filing deadline \u2014 RepKate platform",
      "name": "Deadline Alert",
      "input": {
        "to": {
          "$ref": "inputs.ca_whatsapp"
        },
        "body": "TDS Return for {{$.steps.step_generate_return.output.period}} ready for filing.\n\nTAN: {{$.inputs.tan_number}}\nTotal TDS: {{$.steps.step_compute_tds.output.total_tds}}\nDeadline: {{$.steps.step_generate_return.output.filing_deadline}}\n\nFile on TRACES portal."
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_verify_credit",
      "category": "connector",
      "provider": "traces",
      "action": "check_tds_credit",
      "capabilityRef": "connector.traces.check_tds_credit",
      "purpose": "Verify TDS credit appears in 26AS after filing",
      "name": "Verify TDS Credit in 26AS",
      "input": {
        "tan": {
          "$ref": "inputs.tan_number"
        },
        "period": "previous_quarter"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_filing_confirm",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Confirm TDS return filed and credit reflected \u2014 RepKate platform",
      "name": "Filing Confirmation",
      "input": {
        "to": {
          "$ref": "inputs.ca_whatsapp"
        },
        "body": "TDS Return Status:\n\n27A Acknowledged: {{$.steps.step_verify_credit.output.acknowledged}}\nTDS Credit Verified: {{$.steps.step_verify_credit.output.credit_confirmed}}\n\nNext filing due: {{$.steps.step_generate_return.output.next_deadline}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:tally",
      "kind": "credential",
      "provider_ref": "connector_ref:tally",
      "required": true,
      "label": "Tally Connection",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:tan",
      "kind": "profile",
      "required": true,
      "label": "TAN Registration",
      "resolve_at": "provision"
    }
  ],
  "scheduler": {
    "cron_expression": "0 9 5 */3 *",
    "timezone": "Asia/Kolkata"
  },
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "repkate_ai",
    "tally",
    "traces",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_tds_assistant",
    "slug": "tds-deduction-filing-assistant",
    "name": "TDS Deduction & Filing Assistant",
    "description": "Detect TDS-liable payments \u2192 AI checks section + rate \u2192 compute TDS \u2192 verify PAN via TRACES \u2192 generate 26Q return draft \u2192 CA review.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "tax",
  "tags": [
    "tds",
    "tax",
    "compliance",
    "traces",
    "tally"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 5,
  "risk_level": "low",
  "human_review_required": true
}
```

## Vendor Bill Processing & Payment Scheduling

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_vendor_bill_processing",
  "version": "1.0.0",
  "name": "Vendor Bill Processing & Payment Scheduling",
  "inputs": [
    {
      "name": "accounting_software",
      "type": "string",
      "required": true,
      "label": "Accounting Software"
    },
    {
      "name": "payment_gateway",
      "type": "string",
      "required": true,
      "label": "Payment Gateway"
    },
    {
      "name": "auto_approve_threshold",
      "type": "number",
      "required": false,
      "label": "Auto-Approve Threshold"
    }
  ],
  "steps": [
    {
      "id": "step_receive_bill",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "receive_media",
      "capabilityRef": "connector.whatsapp_cloud_api.receive_media",
      "purpose": "Vendor sends bill via WhatsApp \u2014 receive image/PDF",
      "name": "Receive Vendor Bill",
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ocr_bill",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "ocr_receipt",
      "capabilityRef": "ai_agent.repkate_ai.ocr_receipt",
      "purpose": "AI extracts vendor name, invoice#, amount, due date, GSTIN, line items",
      "name": "AI Bill OCR",
      "input": {
        "image": {
          "$ref": "steps.step_receive_bill.output.media_url"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_match_po",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "match_po_to_bill",
      "capabilityRef": "ai_agent.repkate_ai.match_po_to_bill",
      "purpose": "AI matches bill to purchase order and goods receipt",
      "name": "Match Bill to PO",
      "input": {
        "bill": {
          "$ref": "steps.step_ocr_bill.output"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_human_approval",
      "category": "human",
      "kind": "human",
      "purpose": "Manager reviews and approves vendor bill for payment",
      "name": "Manager Bill Approval",
      "input": {
        "vendor": {
          "$ref": "steps.step_ocr_bill.output.vendor_name"
        },
        "amount": {
          "$ref": "steps.step_ocr_bill.output.total_amount"
        },
        "invoice_number": {
          "$ref": "steps.step_ocr_bill.output.invoice_number"
        },
        "due_date": {
          "$ref": "steps.step_ocr_bill.output.due_date"
        },
        "po_match": {
          "$ref": "steps.step_match_po.output.match_status"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    },
    {
      "id": "step_record_expense",
      "category": "connector",
      "provider": "profitbooks",
      "action": "record_expense",
      "capabilityRef": "connector.profitbooks.record_expense",
      "purpose": "Record bill as expense/payable in ProfitBooks",
      "name": "Record in ProfitBooks",
      "credential_ref": "credential_ref:profitbooks",
      "required_refs": [
        "credential_ref:profitbooks"
      ],
      "input": {
        "vendor": {
          "$ref": "steps.step_ocr_bill.output.vendor_name"
        },
        "amount": {
          "$ref": "steps.step_ocr_bill.output.total_amount"
        },
        "gstin": {
          "$ref": "steps.step_ocr_bill.output.vendor_gstin"
        },
        "invoice_number": {
          "$ref": "steps.step_ocr_bill.output.invoice_number"
        },
        "due_date": {
          "$ref": "steps.step_ocr_bill.output.due_date"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_schedule_payment",
      "category": "connector",
      "provider": "phonepe",
      "action": "create_order",
      "capabilityRef": "connector.phonepe.create_order",
      "purpose": "Schedule UPI payment to vendor on due date",
      "name": "Schedule Vendor Payment",
      "credential_ref": "credential_ref:phonepe",
      "required_refs": [
        "credential_ref:phonepe"
      ],
      "input": {
        "amount": {
          "$ref": "steps.step_ocr_bill.output.total_amount"
        },
        "vendor_upi": {
          "$ref": "steps.step_ocr_bill.output.vendor_upi"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_confirm_vendor",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send payment confirmation to vendor via WhatsApp \u2014 RepKate platform",
      "name": "Payment Confirmation to Vendor",
      "input": {
        "to": {
          "$ref": "steps.step_receive_bill.output.sender_phone"
        },
        "body": "Payment processed!\n\nInvoice: #{{$.steps.step_ocr_bill.output.invoice_number}}\nAmount: {{$.steps.step_ocr_bill.output.total_amount}}\nReference: {{$.steps.step_schedule_payment.output.transaction_id}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:profitbooks",
      "kind": "credential",
      "provider_ref": "connector_ref:profitbooks",
      "required": true,
      "label": "ProfitBooks Account",
      "resolve_at": "provision"
    },
    {
      "ref": "credential_ref:phonepe",
      "kind": "credential",
      "provider_ref": "connector_ref:phonepe",
      "required": true,
      "label": "PhonePe Payment Gateway",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:purchase_orders",
      "kind": "profile",
      "required": false,
      "label": "Active Purchase Orders",
      "resolve_at": "provision"
    }
  ],
  "triggers": [
    {
      "id": "trigger_vendor_bill",
      "capabilityRef": "connector.whatsapp_cloud_api.receive_media",
      "input": {}
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "phonepe",
    "profitbooks",
    "repkate_ai",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_vendor_bill_processing",
    "slug": "vendor-bill-processing-payment",
    "name": "Vendor Bill Processing & Payment Scheduling",
    "description": "Vendor sends bill via WhatsApp \u2192 AI OCR + PO match \u2192 approval routing \u2192 auto-pay on due date \u2192 WhatsApp confirmation to vendor.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "banking",
  "tags": [
    "finance",
    "vendor",
    "bill",
    "payment",
    "ocr"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 4,
  "risk_level": "low",
  "human_review_required": true
}
```

## WhatsApp-First Customer Support Helpdesk

### workflow_json

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_whatsapp_helpdesk",
  "version": "1.0.0",
  "name": "WhatsApp-First Customer Support Helpdesk",
  "inputs": [
    {
      "name": "business_name",
      "type": "string",
      "required": true,
      "label": "Business Name",
      "description": "Used in auto-replies."
    },
    {
      "name": "support_agents",
      "type": "json",
      "required": false,
      "label": "Support Agent WhatsApp Numbers",
      "description": "Agents to route complex queries to."
    }
  ],
  "steps": [
    {
      "id": "step_receive_message",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "receive_message",
      "capabilityRef": "connector.whatsapp_cloud_api.receive_message",
      "purpose": "Receive incoming customer message via WhatsApp",
      "name": "Receive Customer Query",
      "input": {},
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_classify",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "classify_intent",
      "capabilityRef": "ai_agent.repkate_ai.classify_intent",
      "purpose": "AI classifies customer intent: order_status, return_request, product_query, complaint, billing",
      "name": "AI Intent Classification",
      "input": {
        "message": {
          "$ref": "steps.step_receive_message.output.message"
        },
        "sender_name": {
          "$ref": "steps.step_receive_message.output.sender_name"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_track_order",
      "category": "connector",
      "provider": "shiprocket",
      "action": "track_shipment",
      "capabilityRef": "connector.shiprocket.track_shipment",
      "purpose": "Look up tracking info for the customer's order",
      "name": "Track Order",
      "credential_ref": "credential_ref:shiprocket",
      "required_refs": [
        "credential_ref:shiprocket"
      ],
      "input": {
        "awb_number": {
          "$ref": "steps.step_ai_classify.output.extracted_awb"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_reply_order_status",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Auto-reply order status to customer \u2014 RepKate platform WhatsApp",
      "name": "Send Order Status",
      "input": {
        "to": {
          "$ref": "steps.step_receive_message.output.sender_phone"
        },
        "body": "Your order #{{$.steps.step_ai_classify.output.extracted_order_id}} is currently: {{$.steps.step_track_order.output.current_status}}\n\nTracking: {{$.steps.step_track_order.output.tracking_url}}\nExpected delivery: {{$.steps.step_track_order.output.estimated_delivery}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_ai_respond",
      "category": "ai_agent",
      "provider": "repkate_ai",
      "action": "generate_response",
      "capabilityRef": "ai_agent.repkate_ai.generate_response",
      "purpose": "AI generates response from knowledge base + order data",
      "name": "AI Response Generation",
      "input": {
        "message": {
          "$ref": "steps.step_receive_message.output.message"
        },
        "intent": {
          "$ref": "steps.step_ai_classify.output.intent"
        },
        "business_name": {
          "$ref": "inputs.business_name"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_send_auto_reply",
      "category": "connector",
      "provider": "whatsapp_cloud_api",
      "action": "send_text_message",
      "capabilityRef": "connector.whatsapp_cloud_api.send_text_message",
      "purpose": "Send AI-generated answer to customer \u2014 RepKate platform WhatsApp",
      "name": "Auto-Reply Customer",
      "input": {
        "to": {
          "$ref": "steps.step_receive_message.output.sender_phone"
        },
        "body": "{{$.steps.step_ai_respond.output.response}}\n\n- {{$.inputs.business_name}}"
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      }
    },
    {
      "id": "step_human_agent",
      "category": "human",
      "kind": "human",
      "purpose": "Route to human support agent for manual response",
      "name": "Route to Human Agent",
      "input": {
        "customer_name": {
          "$ref": "steps.step_receive_message.output.sender_name"
        },
        "customer_phone": {
          "$ref": "steps.step_receive_message.output.sender_phone"
        },
        "message": {
          "$ref": "steps.step_receive_message.output.message"
        },
        "intent": {
          "$ref": "steps.step_ai_classify.output.intent"
        },
        "ai_suggestion": {
          "$ref": "steps.step_ai_respond.output.response"
        },
        "confidence": {
          "$ref": "steps.step_ai_respond.output.confidence"
        }
      },
      "on_failure": {
        "strategy": "fail",
        "notify": false
      },
      "capabilityRef": "human.human.approval",
      "provider": "human",
      "action": "approval"
    }
  ],
  "triggers": [
    {
      "id": "trigger_whatsapp",
      "capabilityRef": "connector.whatsapp_cloud_api.receive_message",
      "input": {}
    }
  ],
  "requirements": [
    {
      "ref": "credential_ref:shiprocket",
      "kind": "credential",
      "provider_ref": "connector_ref:shiprocket",
      "required": false,
      "label": "Shiprocket Account",
      "resolve_at": "provision"
    },
    {
      "ref": "profile_ref:support_knowledge_base",
      "kind": "profile",
      "required": false,
      "label": "Support Knowledge Base",
      "resolve_at": "provision"
    }
  ],
  "settings": {
    "strict_types": false
  },
  "on_failure": {
    "strategy": "fail",
    "notify": false
  }
}
```

### portals_json

```json
{
  "primary_portals": [],
  "portals": {},
  "connectors": [
    "repkate_ai",
    "shiprocket",
    "whatsapp_cloud_api"
  ]
}
```

### metadata_json

```json
{
  "template_db_fields": {
    "id": "tmpl_whatsapp_helpdesk",
    "slug": "whatsapp-customer-support-helpdesk",
    "name": "WhatsApp-First Customer Support Helpdesk",
    "description": "Customer messages \u2192 AI classifies intent \u2192 order status auto-reply / product Q&A / human agent for complex issues.",
    "version": "1.0.0",
    "status": "draft",
    "source": "curated"
  },
  "category": "utility",
  "tags": [
    "support",
    "helpdesk",
    "whatsapp",
    "ai",
    "customer"
  ],
  "is_featured": false,
  "expected_runtime_minutes": 4,
  "risk_level": "low",
  "human_review_required": true
}
```
