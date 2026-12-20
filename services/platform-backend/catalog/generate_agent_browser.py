#!/usr/bin/env python3
"""Generate catalog entries for the agent.* and browser.repkate.* capabilities.

Both namespaces are referenced by the template library but had no catalog rows,
so the composer could not find them and the plan compiler had nothing to
validate against.

Shape matches catalog/builtins/*.json exactly — same keys, same order — so these
seed through the existing loader with no special case.
"""

from __future__ import annotations

import json
import pathlib

OUT = pathlib.Path(__file__).parent
AGENT_DIR = OUT / "agents"
BROWSER_DIR = OUT / "browser"

OBJ = {"type": "object"}
STR = {"type": "string"}
NUM = {"type": "number"}
BOOL = {"type": "boolean"}
ARR = {"type": "array"}


def schema(**props):
    required = [k for k, v in props.items() if v.pop("_req", False)]
    return {
        "type": "object",
        "properties": props,
        **({"required": required} if required else {}),
    }


def f(t, desc, req=False):
    return {**t, "description": desc, "_req": req}


# ── agents ───────────────────────────────────────────────────────────────────
# provider -> (display name, description, {action: (summary, input, output)})
AGENTS: dict[str, tuple[str, str, dict]] = {
    "finance": ("Finance Agent", "Reads financial documents and reconciles money movement.", {
        "categorize_expense": ("Assign an expense to a ledger category with a confidence score.",
            schema(expense=f(OBJ, "Expense record with amount, vendor and description", True),
                   categories=f(ARR, "Allowed ledger categories")),
            schema(category=f(STR, "Chosen category"), confidence=f(NUM, "0-1"),
                   reason=f(STR, "Why this category"))),
        "check_tds_applicability": ("Decide whether TDS applies to a payment and at what section and rate.",
            schema(payment=f(OBJ, "Payment with amount, payee type and PAN status", True),
                   financial_year=f(STR, "e.g. 2026-27")),
            schema(applicable=f(BOOL, "Whether TDS must be deducted"), section=f(STR, "e.g. 194C"),
                   rate=f(NUM, "Percent"), amount=f(NUM, "TDS to deduct"), reason=f(STR, ""))),
        "generate_tds_return": ("Assemble a TDS return from deduction records.",
            schema(deductions=f(ARR, "Deduction records for the quarter", True),
                   quarter=f(STR, "e.g. Q2"), financial_year=f(STR, "")),
            schema(return_data=f(OBJ, "Return payload"), total_deducted=f(NUM, ""),
                   challan_summary=f(ARR, ""))),
        "reconcile_gst": ("Match GSTR-2B lines against the purchase register and classify the mismatches.",
            schema(gstr2b=f(ARR, "GSTR-2B line items", True),
                   purchase_register=f(ARR, "Own purchase records", True)),
            schema(matched=f(ARR, ""), missing_in_books=f(ARR, ""), missing_in_2b=f(ARR, ""),
                   value_mismatch=f(ARR, ""), summary=f(OBJ, ""))),
        "match_payments": ("Match incoming payments to open invoices.",
            schema(payments=f(ARR, "Bank or gateway credits", True),
                   invoices=f(ARR, "Open invoices", True)),
            schema(matched=f(ARR, "Payment/invoice pairs"), unmatched_payments=f(ARR, ""),
                   unmatched_invoices=f(ARR, ""))),
        "match_po_to_bill": ("Three-way match a vendor bill against its purchase order and receipt.",
            schema(bill=f(OBJ, "Vendor bill", True), purchase_order=f(OBJ, "", True),
                   grn=f(OBJ, "Goods receipt note")),
            schema(matched=f(BOOL, ""), discrepancies=f(ARR, ""), approve_recommended=f(BOOL, ""))),
        "credit_scoring": ("Score a customer's credit risk from payment history and exposure.",
            schema(customer=f(OBJ, "", True), payment_history=f(ARR, ""), outstanding=f(NUM, "")),
            schema(score=f(NUM, "0-100"), band=f(STR, "low|medium|high"),
                   recommended_limit=f(NUM, ""), reason=f(STR, ""))),
        "verify_refund": ("Check a refund request against the original order and policy.",
            schema(request=f(OBJ, "", True), order=f(OBJ, "", True), policy=f(OBJ, "")),
            schema(eligible=f(BOOL, ""), refund_amount=f(NUM, ""), reason=f(STR, ""),
                   requires_approval=f(BOOL, ""))),
    }),
    "inventory": ("Inventory Agent", "Watches stock levels and catalog integrity across channels.", {
        "analyze_inventory": ("Summarise stock health and flag what needs action.",
            schema(inventory=f(ARR, "Current stock by SKU", True), sales_velocity=f(ARR, "")),
            schema(low_stock=f(ARR, ""), overstock=f(ARR, ""), dead_stock=f(ARR, ""),
                   reorder_suggestions=f(ARR, ""), summary=f(STR, ""))),
        "reconcile_stock": ("Compare counted stock against system stock and explain the variance.",
            schema(system_stock=f(ARR, "", True), counted_stock=f(ARR, "", True)),
            schema(variances=f(ARR, ""), total_variance_value=f(NUM, ""), summary=f(STR, ""))),
        "compare_catalogs": ("Diff the same catalog across two channels and report drift.",
            schema(source=f(ARR, "", True), target=f(ARR, "", True),
                   compare_fields=f(ARR, "Fields that must match")),
            schema(missing_in_target=f(ARR, ""), price_drift=f(ARR, ""),
                   content_drift=f(ARR, ""), summary=f(STR, ""))),
        "suggest_bundles": ("Propose product bundles from co-purchase patterns.",
            schema(order_history=f(ARR, "", True), products=f(ARR, "")),
            schema(bundles=f(ARR, "Suggested bundles with rationale"))),
    }),
    "catalog": ("Catalog Agent", "Writes and evaluates product listing content and pricing.", {
        "analyze_product_image": ("Describe a product image and judge whether it meets listing rules.",
            schema(image_url=f(STR, "", True), marketplace=f(STR, "Listing rules to check against")),
            schema(description=f(STR, ""), attributes=f(OBJ, ""), issues=f(ARR, ""),
                   compliant=f(BOOL, ""))),
        "generate_descriptions": ("Write marketplace-ready product copy.",
            schema(product=f(OBJ, "", True), marketplace=f(STR, ""), tone=f(STR, "")),
            schema(title=f(STR, ""), description=f(STR, ""), bullets=f(ARR, ""))),
        "generate_keywords": ("Produce search keywords and backend terms for a listing.",
            schema(product=f(OBJ, "", True), marketplace=f(STR, "")),
            schema(keywords=f(ARR, ""), backend_terms=f(ARR, ""))),
        "analyze_product_performance": ("Explain why a product is or is not selling.",
            schema(product=f(OBJ, "", True), sales=f(ARR, ""), views=f(NUM, ""), returns=f(ARR, "")),
            schema(verdict=f(STR, ""), drivers=f(ARR, ""), recommendations=f(ARR, ""))),
        "compare_prices": ("Compare a price against competitors and recommend a move.",
            schema(product=f(OBJ, "", True), competitor_prices=f(ARR, "", True), floor=f(NUM, "")),
            schema(position=f(STR, ""), recommended_price=f(NUM, ""), rationale=f(STR, ""))),
        "research_pricing": ("Research the going market rate for a product.",
            schema(product=f(OBJ, "", True), market=f(STR, "")),
            schema(price_range=f(OBJ, ""), median=f(NUM, ""), sources=f(ARR, ""))),
    }),
    "sales": ("Sales Agent", "Scores leads, predicts churn and values customers.", {
        "score_lead": ("Score an inbound lead and suggest the next action.",
            schema(lead=f(OBJ, "", True), criteria=f(OBJ, "")),
            schema(score=f(NUM, "0-100"), band=f(STR, "hot|warm|cold"),
                   next_action=f(STR, ""), reason=f(STR, ""))),
        "deduplicate_lead": ("Decide whether a lead already exists in the pipeline.",
            schema(lead=f(OBJ, "", True), existing_leads=f(ARR, "", True)),
            schema(is_duplicate=f(BOOL, ""), match_id=f(STR, ""), confidence=f(NUM, ""))),
        "predict_churn": ("Flag customers likely to churn and say why.",
            schema(customers=f(ARR, "", True), activity=f(ARR, "")),
            schema(at_risk=f(ARR, "Customers with risk score and reason"), summary=f(STR, ""))),
        "calculate_ltv": ("Estimate customer lifetime value from order history.",
            schema(customer=f(OBJ, "", True), orders=f(ARR, "", True)),
            schema(ltv=f(NUM, ""), avg_order_value=f(NUM, ""), predicted_orders=f(NUM, ""),
                   segment=f(STR, ""))),
        "calculate_commission": ("Work out sales commission against a plan.",
            schema(sales=f(ARR, "", True), plan=f(OBJ, "Commission rules", True)),
            schema(by_rep=f(ARR, ""), total=f(NUM, ""), breakdown=f(ARR, ""))),
        "analyze_nps": ("Turn NPS responses into themes and actions.",
            schema(responses=f(ARR, "", True)),
            schema(nps=f(NUM, ""), promoters=f(NUM, ""), detractors=f(NUM, ""),
                   themes=f(ARR, ""), actions=f(ARR, ""))),
    }),
    "people": ("People Agent", "Handles hiring, leave and payroll calculations.", {
        "screen_resumes": ("Rank resumes against a role and explain each score.",
            schema(resumes=f(ARR, "", True), job_description=f(STR, "", True)),
            schema(ranked=f(ARR, "Candidates with score and rationale"), shortlist=f(ARR, ""))),
        "check_leave_balance": ("Check a leave request against balance and policy.",
            schema(request=f(OBJ, "", True), balance=f(OBJ, "", True), policy=f(OBJ, "")),
            schema(approved=f(BOOL, ""), remaining=f(NUM, ""), conflicts=f(ARR, ""),
                   reason=f(STR, ""))),
        "calculate_bonus": ("Calculate a performance bonus from ratings and policy.",
            schema(employee=f(OBJ, "", True), ratings=f(OBJ, ""), policy=f(OBJ, "", True)),
            schema(amount=f(NUM, ""), components=f(ARR, ""), rationale=f(STR, ""))),
    }),
    "support": ("Support Agent", "Reads inbound messages and drafts replies.", {
        "classify_intent": ("Classify an inbound message and route it.",
            schema(message=f(STR, "", True), intents=f(ARR, "Allowed intents"),
                   context=f(OBJ, "")),
            schema(intent=f(STR, ""), confidence=f(NUM, ""), urgency=f(STR, ""),
                   route_to=f(STR, ""))),
        "generate_response": ("Draft a reply to a customer message.",
            schema(message=f(STR, "", True), context=f(OBJ, ""), tone=f(STR, ""),
                   knowledge=f(ARR, "Reference material")),
            schema(reply=f(STR, ""), confidence=f(NUM, ""), escalate=f(BOOL, ""))),
    }),
    "compliance": ("Compliance Agent", "Verifies documents and checks work against policy.", {
        "check_policy": ("Check a request against written policy.",
            schema(request=f(OBJ, "", True), policy=f(STR, "", True)),
            schema(compliant=f(BOOL, ""), violations=f(ARR, ""), reason=f(STR, ""))),
        "verify_documents": ("Verify submitted documents are present, legible and consistent.",
            schema(documents=f(ARR, "", True), required=f(ARR, "Document types required")),
            schema(verified=f(BOOL, ""), missing=f(ARR, ""), issues=f(ARR, ""),
                   extracted=f(OBJ, ""))),
        "generate_kyc_report": ("Assemble a KYC report from verified documents.",
            schema(customer=f(OBJ, "", True), documents=f(ARR, "", True), checks=f(ARR, "")),
            schema(report=f(OBJ, ""), risk_band=f(STR, ""), approved=f(BOOL, ""),
                   flags=f(ARR, ""))),
        "generate_legal_notice": ("Draft a recovery or breach notice from a template and case facts.",
            schema(case=f(OBJ, "", True), notice_type=f(STR, "", True), template=f(STR, "")),
            schema(notice=f(STR, ""), subject=f(STR, ""), requires_review=f(BOOL, ""))),
    }),
    "document": ("Document Agent", "Extracts structure from unstructured input.", {
        "ocr_receipt": ("Read a receipt or invoice image into structured fields.",
            schema(file_url=f(STR, "", True), document_type=f(STR, "")),
            schema(vendor=f(STR, ""), date=f(STR, ""), total=f(NUM, ""), tax=f(NUM, ""),
                   line_items=f(ARR, ""), gstin=f(STR, ""), confidence=f(NUM, ""))),
        "parse_form_data": ("Normalise a raw form submission into typed fields.",
            schema(submission=f(OBJ, "", True), target_schema=f(OBJ, "")),
            schema(parsed=f(OBJ, ""), errors=f(ARR, ""))),
        "extract_action_items": ("Pull owners, tasks and dates out of notes or a transcript.",
            schema(text=f(STR, "", True), participants=f(ARR, "")),
            schema(action_items=f(ARR, "Task, owner and due date"), summary=f(STR, ""),
                   decisions=f(ARR, ""))),
        "detect_events": ("Find dated events in a document or feed.",
            schema(source=f(STR, "", True), event_types=f(ARR, "")),
            schema(events=f(ARR, "Type, date and detail"))),
    }),
    "content": ("Content Agent", "Writes and reviews marketing content.", {
        "generate_campaign": ("Draft a campaign for a channel and audience.",
            schema(brief=f(OBJ, "", True), channel=f(STR, "", True), audience=f(STR, "")),
            schema(subject=f(STR, ""), body=f(STR, ""), variants=f(ARR, ""), cta=f(STR, ""))),
        "curate_content": ("Select and order content for a newsletter or feed.",
            schema(candidates=f(ARR, "", True), audience=f(STR, ""), count=f(NUM, "")),
            schema(selected=f(ARR, ""), rationale=f(STR, ""))),
        "review_content": ("Review content for tone, accuracy and policy before it ships.",
            schema(content=f(STR, "", True), guidelines=f(STR, "")),
            schema(approved=f(BOOL, ""), issues=f(ARR, ""), suggested_edits=f(ARR, ""))),
        "generate_review": ("Draft a response to a customer review.",
            schema(review=f(OBJ, "", True), tone=f(STR, "")),
            schema(response=f(STR, ""), sentiment=f(STR, ""), escalate=f(BOOL, ""))),
    }),
    "insights": ("Insights Agent", "Summarises across sources and scores counterparties.", {
        "generate_morning_brief": ("Summarise overnight activity into a short brief.",
            schema(sources=f(OBJ, "Named data blocks to summarise", True),
                   audience=f(STR, ""), max_length=f(NUM, "")),
            schema(brief=f(STR, ""), highlights=f(ARR, ""), alerts=f(ARR, ""))),
        "score_vendors": ("Score vendors on delivery, quality and price.",
            schema(vendors=f(ARR, "", True), orders=f(ARR, ""), weights=f(OBJ, "")),
            schema(scorecard=f(ARR, "Vendor with score and breakdown"),
                   best=f(STR, ""), worst=f(STR, ""))),
    }),
}

# ── browser ──────────────────────────────────────────────────────────────────
# One RepKate browser capability per portal task. `provider` on the STEP names
# the portal, so each keeps its own credential — the ref only says "RepKate
# drives a browser".
BROWSER = {
    "file_gstr1": ("File GSTR-1", "Sign in to the GST portal and file GSTR-1 for a period.",
        schema(gstin=f(STR, "", True), period=f(STR, "MMYYYY", True),
               invoices=f(ARR, "Outward supplies", True), dry_run=f(BOOL, "Prepare but do not submit")),
        schema(filed=f(BOOL, ""), arn=f(STR, "Acknowledgement reference number"),
               summary=f(OBJ, ""), evidence_url=f(STR, "Screenshot or receipt")), "write", "high"),
    "file_gstr3b": ("File GSTR-3B", "Sign in to the GST portal and file GSTR-3B for a period.",
        schema(gstin=f(STR, "", True), period=f(STR, "MMYYYY", True),
               liability=f(OBJ, "", True), itc=f(OBJ, ""), dry_run=f(BOOL, "")),
        schema(filed=f(BOOL, ""), arn=f(STR, ""), tax_payable=f(NUM, ""),
               evidence_url=f(STR, "")), "write", "high"),
    "generate_eway_bill": ("Generate e-way bill", "Generate an e-way bill on the GST portal for a consignment.",
        schema(gstin=f(STR, "", True), invoice=f(OBJ, "", True), transport=f(OBJ, "", True)),
        schema(ewb_number=f(STR, ""), valid_until=f(STR, ""), pdf_url=f(STR, "")), "write", "medium"),
    "download_bank_statement": ("Download bank statement",
        "Sign in to the bank portal and download a statement for a date range.",
        schema(account_number=f(STR, ""), from_date=f(STR, "YYYY-MM-DD", True),
               to_date=f(STR, "YYYY-MM-DD", True), format=f(STR, "pdf|csv|xls")),
        schema(file_url=f(STR, ""), transactions=f(ARR, ""), closing_balance=f(NUM, "")),
        "read", "medium"),
}



# ── specialist remap ─────────────────────────────────────────────────────────
# The middle slot must name something with its own prompt, tools and output
# contract. "finance" was a folder — GST reconciliation and credit scoring
# share a department, not a system prompt. Each entry below is one agent.
SPECIALIST = {
    "reconcile_gst": ("gst", "reconcile"),
    "check_tds_applicability": ("tds", "check_applicability"),
    "generate_tds_return": ("tds", "prepare_return"),
    "categorize_expense": ("expense", "categorize"),
    "match_payments": ("reconciliation", "match_payments"),
    "match_po_to_bill": ("reconciliation", "match_po_bill"),
    "verify_refund": ("refund", "verify"),
    "credit_scoring": ("credit", "score"),
    "analyze_inventory": ("inventory", "analyze"),
    "reconcile_stock": ("inventory", "reconcile_count"),
    "suggest_bundles": ("merchandising", "suggest_bundles"),
    "analyze_product_performance": ("merchandising", "analyze_performance"),
    "compare_catalogs": ("catalog", "diff"),
    "analyze_product_image": ("catalog", "read_image"),
    "generate_descriptions": ("listing_writer", "describe"),
    "generate_keywords": ("listing_writer", "keywords"),
    "compare_prices": ("pricing", "compare"),
    "research_pricing": ("pricing", "research"),
    "score_lead": ("lead", "score"),
    "deduplicate_lead": ("lead", "dedupe"),
    "predict_churn": ("customer", "predict_churn"),
    "calculate_ltv": ("customer", "calculate_ltv"),
    "analyze_nps": ("customer", "analyze_nps"),
    "calculate_commission": ("payroll", "commission"),
    "calculate_bonus": ("payroll", "bonus"),
    "screen_resumes": ("recruiting", "screen"),
    "check_leave_balance": ("hr_policy", "check_leave"),
    "classify_intent": ("triage", "classify_intent"),
    "generate_response": ("support_writer", "reply"),
    "generate_review": ("support_writer", "review_reply"),
    "generate_campaign": ("marketing", "campaign"),
    "curate_content": ("marketing", "curate"),
    "review_content": ("brand_review", "check"),
    "check_policy": ("policy", "check"),
    "verify_documents": ("kyc", "verify_documents"),
    "generate_kyc_report": ("kyc", "report"),
    "generate_legal_notice": ("legal", "draft_notice"),
    "ocr_receipt": ("document", "read_receipt"),
    "parse_form_data": ("document", "parse_form"),
    "detect_events": ("document", "detect_events"),
    "extract_action_items": ("meeting", "extract_actions"),
    "generate_morning_brief": ("briefing", "morning"),
    "score_vendors": ("vendor", "score"),
}

#: One line per specialist: what this agent is for. Written per agent because
#: the description is what the composer reads when choosing between them.
SPECIALIST_ABOUT = {
    "gst": ("GST Agent", "Reconciles GST returns against your own books."),
    "tds": ("TDS Agent", "Decides TDS applicability and prepares returns."),
    "expense": ("Expense Agent", "Classifies spend into ledger categories."),
    "reconciliation": ("Reconciliation Agent", "Matches payments, bills and purchase orders."),
    "refund": ("Refund Agent", "Checks refund requests against the order and policy."),
    "credit": ("Credit Agent", "Scores customer credit risk and exposure."),
    "inventory": ("Inventory Agent", "Reads stock levels and explains variance."),
    "merchandising": ("Merchandising Agent", "Finds what to bundle, push or drop."),
    "catalog": ("Catalog Agent", "Checks listing integrity across channels."),
    "listing_writer": ("Listing Writer", "Writes marketplace product copy and keywords."),
    "pricing": ("Pricing Agent", "Researches and compares market pricing."),
    "lead": ("Lead Agent", "Scores and de-duplicates inbound leads."),
    "customer": ("Customer Agent", "Values customers and predicts churn."),
    "payroll": ("Payroll Agent", "Calculates commission and bonus against a plan."),
    "recruiting": ("Recruiting Agent", "Screens and ranks candidates against a role."),
    "hr_policy": ("HR Policy Agent", "Checks requests against leave and HR policy."),
    "triage": ("Triage Agent", "Classifies inbound messages and routes them."),
    "support_writer": ("Support Writer", "Drafts replies to customers and reviews."),
    "marketing": ("Marketing Agent", "Drafts and curates campaign content."),
    "brand_review": ("Brand Review Agent", "Checks content against brand and policy before it ships."),
    "policy": ("Policy Agent", "Checks a request against written policy."),
    "kyc": ("KYC Agent", "Verifies identity documents and assembles KYC reports."),
    "legal": ("Legal Agent", "Drafts recovery and breach notices."),
    "document": ("Document Agent", "Extracts structure from receipts, forms and files."),
    "meeting": ("Meeting Agent", "Pulls decisions and action items out of notes."),
    "briefing": ("Briefing Agent", "Summarises across sources into a short brief."),
    "vendor": ("Vendor Agent", "Scores vendors on delivery, quality and price."),
}


def entry(*, provider, display_name, provider_description, ref, action, category,
          description, inp, out, runner, effect, risk, tags, display_category,
          connection="none", requires_approval=False):
    return {
        "provider": provider,
        "display_name": display_name,
        "provider_description": provider_description,
        "icon_url": None,
        "connection": connection,
        "connection_specs": [],
        "show_on_ui": True,
        "featured": "f2",
        "display_category": display_category,
        "long_description": provider_description,
        "capability_ref": ref,
        "version": "1",
        "action": action,
        "type": "action",
        "category": category,
        "description": description,
        "tags": tags,
        "input_schema": inp,
        "output_schema": out,
        "safety": {
            "effect": effect,
            "risk": risk,
            "requires_approval": requires_approval,
            # A browser step drives a real portal; replaying it could file twice.
            "supports_idempotency": effect == "read",
        },
        "executor": {
            "runner": runner,
            "provider": provider,
            "action": action,
            "input_map": {k: k for k in inp.get("properties", {})},
            "output_map": {k: k for k in out.get("properties", {})},
        },
        "is_default": True,
        "enabled": True,
    }


def main() -> None:
    AGENT_DIR.mkdir(parents=True, exist_ok=True)
    BROWSER_DIR.mkdir(parents=True, exist_ok=True)
    n = 0

    for _domain, (_d, _pd, actions) in AGENTS.items():
        for old_action, (desc, inp, out) in actions.items():
            specialist, verb = SPECIALIST[old_action]
            display, pdesc = SPECIALIST_ABOUT[specialist]
            ref = f"agent.{specialist}.{verb}"
            (AGENT_DIR / f"{ref}.json").write_text(
                json.dumps(entry(
                    provider=specialist, display_name=display, provider_description=pdesc,
                    ref=ref, action=verb, category="agent", description=desc,
                    inp=inp, out=out, runner="AgentRunner",
                    effect="read", risk="low",
                    tags=["agent", specialist, *verb.split("_")],
                    display_category="AI Agents",
                ), indent=2) + "\n")
            n += 1

    for action, (display, desc, inp, out, effect, risk) in BROWSER.items():
        ref = f"browser.repkate.{action}"
        (BROWSER_DIR / f"{ref}.json").write_text(
            json.dumps(entry(
                provider="repkate", display_name="RepKate Browser",
                provider_description="Drives a real browser session, signed in as you, "
                                     "for portals that have no API.",
                ref=ref, action=action, category="browser", description=desc,
                inp=inp, out=out, runner="BrowserRunner", effect=effect, risk=risk,
                tags=["browser", "portal", *action.split("_")],
                display_category="Browser",
                # The portal login is supplied per step via the step's provider.
                connection="credential",
                requires_approval=(effect == "write"),
            ), indent=2) + "\n")
        n += 1

    print(f"wrote {n} capabilities")
    print(f"  agents  {len(list(AGENT_DIR.glob('*.json'))):3d}  ->  {AGENT_DIR}")
    print(f"  browser {len(list(BROWSER_DIR.glob('*.json'))):3d}  ->  {BROWSER_DIR}")


if __name__ == "__main__":
    main()
