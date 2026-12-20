"""Hand-authored requests and labels for the workflow-vs-agent classifier eval.

This file is the JUDGEMENT. `dataset.py` is the plumbing that joins it to the raw
research rows. Keeping them apart means a human adjudicating a label edits one
reviewable table and never touches the extractor.

Per row id:
    request     the ONE LINE a small-business owner would actually type, derived
                from the row's Name + "What it does". First person, no jargon.
                This is the ONLY field the classifier ever sees.
    label       "workflow" | "agent_workflow"
    reason      one sentence, quoting the evidence phrase that decided it
    confidence  "high" | "low" — LOW means a human could argue the other way and
                should adjudicate before anyone trusts this row's contribution.

The rule applied, verbatim from the brief:
    Can the steps be written down without the word "depending" — or, if it does
    depend, can EVERY case be listed? Every case listable -> workflow.
    Cases that cannot be listed in advance -> agent.

Consistency call made while labelling, stated so it can be disagreed with:
a hard EXTRACTION step (OCR a bill, parse a PDF statement) inside an otherwise
fixed arrow-chain was labelled `workflow`. Only rows where the SEQUENCE ITSELF
varies unlistably — "reads and decides", "learned rules", "genuinely ambiguous"
— were labelled `agent_workflow`. Rows where that call is close are marked LOW.
"""

from __future__ import annotations

#: id -> (request, label, reason, confidence)
LABELS: dict[str, tuple[str, str, str, str]] = {
    "r001": (
        "Every month I need my supplier invoices on the GST portal matched against my purchase register, and the suppliers who haven't uploaded chased until they do.",
        "workflow",
        "Difference types are a closed named list — 'missing in 2B, missing in books, value/GSTIN/rate mismatch, RCM' — and the rest is one fixed arrow-chain.",
        "high",
    ),
    "r002": (
        "I want one place that knows every client's filing due dates, tells me which documents are still missing, and keeps reminding the client on WhatsApp until they send them.",
        "workflow",
        "The escalation is spelled out as fixed rungs, 'WhatsApp ladder (T-10/T-5/T-2/overdue)'.",
        "high",
    ),
    "r003": (
        "I want my bank statement read and each entry posted to the right account in my books, with only the ones it isn't sure about left for me to check.",
        "workflow",
        "ADJUDICATED 2026-08-29 (was agent_workflow/high): the sequence is fixed - read statement, classify each entry, post or queue. 'Learned rules' and 'confident ones' describe the classify STEP's internals, and the chart of accounts is a named list. Bounded AI step in a fixed chain.",
        "high",
    ),
    "r004": (
        "Pull my clients' tax credit statements from the income tax site and tell me where they don't agree with the books.",
        "workflow",
        "Deterministic join — 'match by PAN/TAN + amount + period' — and the gap types are named in advance (short deduction, wrong PAN, income absent from books).",
        "high",
    ),
    "r005": (
        "For each audit I want the document request list sent to the client and tracked, so I always know what's come in and what's still pending.",
        "workflow",
        "A tracker with fixed states: 'tracks each document to received/reviewed/queried' plus a reminder ladder.",
        "high",
    ),
    "r006": (
        "Keep my fixed asset register updated every month with new purchases and disposals, and work out the depreciation both ways.",
        "workflow",
        "Pure arithmetic against two published rate tables — 'computes depreciation under Companies Act and Income Tax Act separately'.",
        "high",
    ),
    "r007": (
        "Create the e-way bill when we dispatch, keep the vehicle details updated, and warn me before it expires.",
        "workflow",
        "Fixed chain ending in a date comparison, 'monitor validity vs route -> prompt Part-B updates -> extend or alert'.",
        "high",
    ),
    "r008": (
        "Generate the invoice reference number for every B2B invoice, retry if it fails, and don't let anything dispatch without one.",
        "workflow",
        "Retries are driven by an enumerated 'failure taxonomy' — 'retry classified failures -> alert on hard failures'.",
        "high",
    ),
    "r009": (
        "Prepare our monthly PF and ESI file from payroll, file it, and check the challan we paid against what payroll said.",
        "workflow",
        "Validation is a listed rule set, 'validate UAN/IP/wage rules', and reconciliation is paid-vs-intended arithmetic.",
        "high",
    ),
    "r010": (
        "Watch the tax portals and our registered email for any new notice, work out the deadline, and put it on someone's desk.",
        "workflow",
        "'classify type/section' looks open-ended but statutory notice sections are a published finite set, so every case IS listable.",
        "low",
    ),
    "r011": (
        "For every foreign payment, collect the vendor's tax documents, work out the withholding, and get the forms filed before it goes to the bank.",
        "workflow",
        "The only decision is a table lookup — 'treaty/withholding decision' against a 'treaty rate table'.",
        "high",
    ),
    "r012": (
        "Track our annual company filings, chase the directors for signatures, and make sure we file before the late fee kicks in.",
        "workflow",
        "Forms per entity are a fixed list (AOC-4, MGT-7, DIR-3 KYC) with a date-driven chase.",
        "high",
    ),
    "r013": (
        "Chase my overdue invoices - polite reminder first, then a statement, then flag it to me for a call - and stop the moment they pay.",
        "workflow",
        "The evidence literally names the mechanism: 'ladder state machine', with a stated stop condition 'pause on payment'.",
        "high",
    ),
    "r014": (
        "When money lands in my bank account, work out which customer it's from and which invoices it clears, and post the receipt.",
        "workflow",
        "ADJUDICATED 2026-08-29 (was agent_workflow/low): MATCH shape - identify payer, match invoices, post, queue the undecidable. Payer inference is one bounded step; the chain never varies.",
        "high",
    ),
    "r015": (
        "Before we confirm an order, check the customer's credit limit and overdue amount, and send the borderline ones to me to approve.",
        "workflow",
        "A score and two branches — 'auto-approve or route to approver' — both listable.",
        "high",
    ),
    "r016": (
        "Warn me before any small-supplier bill crosses the payment deadline so we don't lose the deduction.",
        "workflow",
        "A clock against a statutory constant, 'track invoice age vs 45/15-day rule'.",
        "high",
    ),
    "r017": (
        "Take a purchase request, check it against the budget, get it approved by the right people, and issue the purchase order.",
        "workflow",
        "Routing is table-driven, 'route approvals by value' via an 'approval matrix engine'.",
        "high",
    ),
    "r018": (
        "Check every supplier bill against the purchase order and the goods we actually received, and only pass the clean ones for payment.",
        "workflow",
        "Match dimensions and tolerances are fixed ('match qty/rate/tax -> auto-pass or classify exception'); only the OCR step is open, and extraction is not a varying sequence.",
        "low",
    ),
    "r019": (
        "When we take on a new supplier, collect their documents, verify the tax numbers and bank account, and then create them in the system.",
        "workflow",
        "Every check is a pass/fail call to a named source — 'verify GSTIN/PAN -> penny-drop bank check -> MSME/Udyam check'.",
        "high",
    ),
    "r020": (
        "Send the same enquiry to my suppliers, collect whatever they send back, and put it in one comparison sheet.",
        "workflow",
        "The chain is fixed and the output is one normalised landed cost; the open part is only 'quote extractor from PDF/image', an extraction step.",
        "low",
    ),
    "r021": (
        "Turn our attendance machine data into payroll input each month and only send me the disputed days to approve.",
        "workflow",
        "A stated rule engine — 'apply OT/shift/late rules -> compute LOP' — with a human approval gate.",
        "high",
    ),
    "r022": (
        "When someone accepts an offer, set up everything for their first day - email, laptop, payroll, PF - and chase whoever's holding it up.",
        "workflow",
        "A fan-out over a fixed task list, 'fan out tasks (IT/asset/payroll/statutory/insurance)', each with an owner and due date.",
        "high",
    ),
    "r023": (
        "When someone resigns, work out their final settlement and track every clearance until we can pay them.",
        "workflow",
        "Named computations plus a tracker — 'compute notice/leave/gratuity -> fan out clearances -> recover loans/advances'.",
        "high",
    ),
    "r024": (
        "Collect each labour contractor's monthly compliance papers, check them against the headcount on site, and hold their bill until it's complete.",
        "workflow",
        "A completeness check with a hard gate, 'deficiency notice -> release/hold invoice'.",
        "high",
    ),
    "r025": (
        "Let my staff submit a photo of a bill, check it against our expense policy, and only send me the ones that break a rule.",
        "workflow",
        "'policy and limit check -> duplicate detection' is a stated rule engine; the exceptions routed to a human are rule breaches, not ambiguity.",
        "high",
    ),
    "r026": (
        "Collect the CVs coming in from job sites, email and WhatsApp, and give me a shortlist for the role with a reason for each.",
        "workflow",
        "ADJUDICATED 2026-08-29 (was agent_workflow/low): collect, parse, score against the role's stated must-haves, rank. Scoring against stated criteria is a bounded step; same steps for every role.",
        "high",
    ),
    "r027": (
        "Find an interview slot that suits the whole panel, let the candidate pick, book it, and rebook if someone drops out.",
        "workflow",
        "A constraint solve plus enumerated events — 'handle decline/rebook' is one listed branch.",
        "high",
    ),
    "r028": (
        "After we make an offer, keep the candidate warm until they join and warn me early if they go quiet.",
        "workflow",
        "The warning is threshold-driven, 'risk score on silence/notice slip -> alert recruiter'.",
        "high",
    ),
    "r029": (
        "Send each new hire for background checks, chase whatever's missing, and give me the final report with anything odd flagged.",
        "workflow",
        "Components are a fixed list (education, employment, address, criminal) each polled to a status.",
        "high",
    ),
    "r030": (
        "Bring all my leads from the website, WhatsApp and the marketplaces into one list, assign them, and escalate if nobody responds in time.",
        "workflow",
        "Assignment is rule-driven, 'assign by rules', with a stated 'SLA timer -> escalate'.",
        "high",
    ),
    "r031": (
        "Build the quote from the deal, apply our price list and discount rules, get approval if it's too low, and send the PDF.",
        "workflow",
        "A 'CPQ rule engine' plus an 'approval matrix' — both enumerable by construction.",
        "high",
    ),
    "r032": (
        "My dealers send orders on WhatsApp as text, voice notes and photos of handwritten pads - I want those turned into sales orders.",
        "workflow",
        "ADJUDICATED 2026-08-29 (was agent_workflow/high): input is unbounded in FORM (text/voice/photo) but the sequence is fixed - normalise, extract items, map to SKUs, create order, ambiguous to human. Multi-modal extraction is hard steps, not an open sequence.",
        "high",
    ),
    "r033": (
        "Tell me before every maintenance contract expires, open the renewal, and chase it if nobody's spoken to the customer.",
        "workflow",
        "Driven off fixed horizons, 'contract expiry horizon (T-90/60/30)', into a reminder ladder.",
        "high",
    ),
    "r034": (
        "Sort incoming support tickets by what they're about and how urgent, send them to the right team, and escalate before we miss the promised time.",
        "workflow",
        "'classify intent/severity' reads open-ended, but the destination classes are the helpdesk's own finite queue and severity lists.",
        "low",
    ),
    "r035": (
        "When a complaint comes in, send the right technician with the machine's history and the spare part likely needed, and close it with proof of service.",
        "workflow",
        "Assignment is a scored lookup, 'match technician by skill/geo/load', and closure is a fixed capture checklist.",
        "high",
    ),
    "r036": (
        "Check whether a repair is under warranty, put the claim pack together, send it to the manufacturer and track the credit.",
        "workflow",
        "Entitlement and cause are both checked against published policy — 'validate cause vs policy'.",
        "high",
    ),
    "r037": (
        "Match every marketplace order against their payout statement, tell me what they deducted, and raise a claim where we've been short-paid.",
        "workflow",
        "Recomputation against a known fee schedule — 'normalise fee taxonomy -> recompute expected payout -> flag shortfalls'.",
        "high",
    ),
    "r038": (
        "Put orders from all my sales channels into one picking list, allocate stock, print labels and push the tracking back.",
        "workflow",
        "Allocation is stated as rules — 'allocate stock by rules (nearest warehouse, expiry, channel priority)'.",
        "high",
    ),
    "r039": (
        "Track every return and RTO until it's physically back with us, match it to the refund, and claim for anything missing or damaged.",
        "workflow",
        "A status chain with named terminal cases, 'detect never-received/damaged -> file claim within window'.",
        "high",
    ),
    "r040": (
        "Keep my stock quantity the same across all my selling channels with a buffer, so I never sell the same unit twice.",
        "workflow",
        "Arithmetic plus a stated policy — 'apply channel buffers/priority -> push updates -> verify accepted'.",
        "high",
    ),
    "r041": (
        "Watch what competitors are charging for my products and change my prices, but never below my margin floor.",
        "workflow",
        "The decision is bounded by a computable constraint, 'propose price within floor', with an approve-or-auto-apply branch.",
        "high",
    ),
    "r042": (
        "Pick the best courier for each shipment on price and delivery record for that pincode, book it and print the label.",
        "workflow",
        "A scoring function over named inputs — 'score couriers on rate/SLA/RTO history' — with one listed 'fallback on failure'.",
        "high",
    ),
    "r043": (
        "When a delivery fails, message the customer on WhatsApp straight away, get their answer and tell the courier what to do next.",
        "workflow",
        "Reasons come from a fixed 'NDR reason taxonomy' and the customer picks from offered options, so every branch is listed.",
        "high",
    ),
    "r044": (
        "Recheck every courier bill against our agreed rates and weights, and raise a dispute for whatever they overcharged.",
        "workflow",
        "Variance types are named in advance — 'weight discrepancies, wrong zone, duplicate AWB, fuel surcharge errors'.",
        "high",
    ),
    "r045": (
        "Track each trip's advances, fuel and toll spend and settle the driver's account at the end.",
        "workflow",
        "A ledger with a fixed 'trip cost model' and one threshold branch, 'exception on overspend'.",
        "high",
    ),
    "r046": (
        "Put together the full export document set for each order and track it through customs until the money comes in.",
        "workflow",
        "One data source generates a fixed document set, then 'track shipping bill/EGM -> collect BL/AWB -> monitor e-BRC' — named milestones.",
        "high",
    ),
    "r047": (
        "Raise the maintenance job when it's due or when the machine hits the running hours, reserve the parts and assign a technician.",
        "workflow",
        "Trigger is a computable threshold, 'PM due date or meter threshold', and the rest is a fixed work-order chain.",
        "high",
    ),
    "r048": (
        "Log every machine breakdown the moment it's reported, time the repair, and give me the downtime numbers by machine.",
        "workflow",
        "Causes come from an enumerated 'cause-code taxonomy' and the outputs are formulas (MTTR/MTBF).",
        "high",
    ),
    "r049": (
        "Record every quality issue, assign someone to find the root cause, and track the fix until it's verified closed.",
        "workflow",
        "The evidence names it: 'CAPA state machine', with fixed stages through to 'verify effectiveness -> close'.",
        "high",
    ),
    "r050": (
        "Compare our production plan against the material we actually have and tell me what will run short and when.",
        "workflow",
        "Deterministic MRP maths — 'explode BOM -> net against stock, WIP and open POs -> compute shortage date per item'.",
        "high",
    ),
    "r051": (
        "Keep track of when every instrument is due for calibration, send it to the lab, and store the certificate.",
        "workflow",
        "A due-date register with one gate, 'block or tag instrument', and a fixed dispatch/return loop.",
        "high",
    ),
    "r052": (
        "Collect each shift's output, downtime and issues into one handover for the next shift and for me.",
        "workflow",
        "Fixed collection plus a stated ledger, 'open-issue carry-forward ledger' with aged-issue escalation.",
        "high",
    ),
    "r053": (
        "Put together the insurance pre-approval packet for each admission, submit it, and chase the approval so the patient isn't held up.",
        "workflow",
        "Packets come from 'per-insurer packet templates' and the chase is a clock; the unlistable part is only 'answer queries' from the insurer.",
        "low",
    ),
    "r054": (
        "Match every insurance payment against what we billed, tell me why they deducted, and file the appeal in time.",
        "workflow",
        "Deductions are classified against a fixed 'deduction taxonomy' (non-payable items, tariff mismatch, documentation).",
        "high",
    ),
    "r055": (
        "Confirm appointments on WhatsApp the day before, let patients reschedule, and fill cancelled slots from the waiting list.",
        "workflow",
        "Fires on fixed offsets, 'T-24h and T-2h', with enumerated responses (confirm, reschedule, cancel).",
        "high",
    ),
    "r056": (
        "Assemble the government scheme claim for each discharge, check it against their checklist, submit it and track the payment.",
        "workflow",
        "The scheme publishes the list — 'validate against scheme checklist' via a 'scheme checklist engine'.",
        "high",
    ),
    "r057": (
        "Track every sample from collection to report and warn us before we miss the promised turnaround time.",
        "workflow",
        "A custody chain with named handoffs and one clock, 'TAT clock with pre-breach alerts'.",
        "high",
    ),
    "r058": (
        "Tell me which medicine batches are close to expiry, where to move them, and raise the supplier return before the window closes.",
        "workflow",
        "Two enumerated remedies — 'recommend transfer to high-velocity store or promotion' — inside a date-driven scan.",
        "high",
    ),
    "r059": (
        "When a test result is dangerously out of range, alert the treating doctor and keep escalating until someone acknowledges it.",
        "workflow",
        "Thresholds are per-test constants, 'critical-range rules per test', and escalation is a stated 'acknowledgement ladder'.",
        "high",
    ),
    "r060": (
        "Collect the daily progress report from every site - manpower, work done, material - and roll it into one project view.",
        "workflow",
        "A fixed form per site rolled up with 'schedule variance calculator' — no branch that cannot be listed.",
        "high",
    ),
    "r061": (
        "Check each subcontractor's running bill against the measurements and our rate schedule, with retention and advances deducted.",
        "workflow",
        "Arithmetic against stored rates — 'match to measurement records and BOQ rates -> apply retention, advance recovery, TDS/GST'.",
        "high",
    ),
    "r062": (
        "Send the payment demand at each construction stage, track what's received, charge interest on delays and chase the rest.",
        "workflow",
        "A 'milestone engine' plus a 'delay interest calculator' and a reminder ladder — all enumerable.",
        "high",
    ),
    "r063": (
        "Take the site's material request, check it against the budget and stock, turn it into a purchase order and record the goods at the gate.",
        "workflow",
        "A budget check then 'approval by value' — a listed threshold branch — through to GRN.",
        "high",
    ),
    "r064": (
        "Raise the term fees, remind parents on WhatsApp with a payment link, match the money received and give me the defaulter list by class.",
        "workflow",
        "A demand-and-ladder cycle; the matcher is narrow ('UPI-to-student matcher') against a known student roll, not open-ended.",
        "high",
    ),
    "r065": (
        "Follow every admission enquiry from the first call through documents and fees, and show me where applicants drop off.",
        "workflow",
        "A fixed funnel with a named cadence, 'follow-up cadence (call/WhatsApp)', and a document checklist.",
        "high",
    ),
    "r066": (
        "Pull together all the data the accreditation body asks for from our systems and tell me what's missing before we submit.",
        "workflow",
        "The regulator publishes the data points, so 'map required data points to source systems' is a finite mapping.",
        "high",
    ),
    "r067": (
        "Build the credit file for each loan application - identity checks, bureau report, bank statement analysis - and give me a decision packet.",
        "workflow",
        "The decision is deferred to a committee and the automation only 'applies policy rules'; the open part is statement analysis over free-text narrations.",
        "low",
    ),
    "r068": (
        "The day an EMI bounces, message the borrower with a payment link, assign a caller or field agent, and follow up every promise to pay.",
        "workflow",
        "Bucketed and rule-allocated — 'score and bucket -> allocate to tele/field by geography and capacity' — with a PTP ledger.",
        "high",
    ),
    "r069": (
        "After we disburse a loan, track every document that still has to come in and escalate the ones that don't.",
        "workflow",
        "The list is fixed per product, 'expand required document list by product -> set deadlines'.",
        "high",
    ),
    "r070": (
        "Start reminding customers well before their policy expires, send a payment link, and give the agent a task if they go quiet.",
        "workflow",
        "Explicit fixed rungs, 'expiry horizon (T-45/30/15/7/expiry)'.",
        "high",
    ),
    "r071": (
        "When a claim comes in, apply the document checklist for that product, chase what's missing, assign a surveyor and keep the customer updated.",
        "workflow",
        "Driven by a stored 'product document matrix' and geography-based surveyor assignment.",
        "high",
    ),
    "r072": (
        "Work out what commission each insurer owes us, match it against their statement, and chase what's short.",
        "workflow",
        "Recomputation from a contract — 'recompute expected brokerage from rate agreement -> flag short/unpaid'.",
        "high",
    ),
    "r073": (
        "Read our signed contracts and warn the owner before any renewal date, notice period or price escalation comes up.",
        "workflow",
        "ADJUDICATED 2026-08-29 (was agent_workflow/low): fetch contracts, extract dates/obligations, compare to today, warn. The extraction uses a model; the chain was drawn in advance. The production prompt lists this very case as a workflow.",
        "high",
    ),
    "r074": (
        "Watch the court lists every day for our cases, tell the advocate the next date, and download any order that's uploaded.",
        "workflow",
        "A poll-and-detect loop over named fields, 'detect listing, next date, order uploaded'.",
        "high",
    ),
    "r075": (
        "Run our board meeting calendar with the right notice periods, keep the statutory registers updated and file on time.",
        "workflow",
        "Calendar arithmetic against statute — 'schedule meeting with notice-period math' — into template generation.",
        "high",
    ),
    "r076": (
        "Pull my ad spend from every platform, join it to actual revenue, and show me cost per customer daily instead of monthly.",
        "workflow",
        "A join and a formula, 'join on UTM/campaign -> compute CAC, ROAS, payback', with threshold anomaly alerts.",
        "high",
    ),
    "r077": (
        "Take a content piece from brief to published across our channels, with review and approval in between, and report how it did.",
        "workflow",
        "Stages are fixed and the per-channel variation is enumerated, 'adapt per channel (length, aspect, hashtags)'.",
        "high",
    ),
    "r078": (
        "Enrich every website enquiry, score it against our ideal customer, route it to the right rep and start the first email within minutes.",
        "workflow",
        "Scoring is explicitly rule-based, 'score against ICP rules', and routing is 'round-robin with capacity'.",
        "high",
    ),
    "r079": (
        "Close each outlet's day - sales by payment mode, cash counted against expected, card and UPI settlements - and flag the variance the same night.",
        "workflow",
        "Reconciliation arithmetic with a stated cutoff, 'escalate variance beyond threshold'.",
        "high",
    ),
    "r080": (
        "Reconcile our Swiggy and Zomato orders against their payouts, tell me what they deducted and dispute what's wrong.",
        "workflow",
        "Recomputation against a contract — 'recompute commission, taxes, ad and penalty deductions against contract'.",
        "high",
    ),
    "r081": (
        "Work out what each outlet needs to reorder from how fast things actually sell, and raise the indent or a transfer.",
        "workflow",
        "A formula — 'compute velocity per SKU per outlet -> apply lead time and safety stock -> net against stock'.",
        "high",
    ),
    "r082": (
        "Schedule the visits promised in each maintenance contract, dispatch the technician, get the customer's sign-off and drive the renewal.",
        "workflow",
        "The contract states the visit count and the chain is fixed through to 'renewal quote before expiry -> reminder ladder'.",
        "high",
    ),
    "r083": (
        "Take building complaints from WhatsApp and the portal, send them to the right vendor or team, and track them against the response time.",
        "workflow",
        "Categories map to a stored 'SLA matrix per category' and vendors are a known list; only the free-text intake is open.",
        "low",
    ),
    "r084": (
        "Build the travel quote from my supplier rates, send a formatted itinerary, and chase every supplier confirmation once they accept.",
        "workflow",
        "Components come from a stored rate store — 'pick components from rate store -> compute cost and margin' — then a confirmation tracker.",
        "high",
    ),
    "r085": (
        "Watch our room rates across the booking sites for mismatches, and give me a draft reply for every new review.",
        "workflow",
        "Parity is a numeric comparison and the reply is generated behind an approval gate; 'sentiment and theme tagging' is the only open-ended part.",
        "low",
    ),
    "r086": (
        "Run a service visit from booking to delivery - job card, estimate sent to the customer for approval, parts, progress updates and invoice.",
        "workflow",
        "A long but finite chain with one explicit gate, 'send for customer approval (WhatsApp link) -> record approval'.",
        "high",
    ),
    "r087": (
        "Forecast which spare parts we'll need from past job cards, net it off against stock, and put one consolidated order to the manufacturer.",
        "workflow",
        "A forecast formula plus a packing rule, 'consolidate to OEM order slabs'.",
        "high",
    ),
    "r088": (
        "Track every vehicle's insurance, fitness, permit and PUC, warn me before they expire and check for new traffic fines.",
        "workflow",
        "A document register keyed on expiry dates plus a poller — every branch is a date comparison.",
        "high",
    ),
    "r089": (
        "Register farmers in the field with their ID and land records, map them to their plots, and check for duplicates.",
        "workflow",
        "Each step is a verification against a named source, 'Aadhaar/PAN verification -> land record lookup -> dedupe against master'.",
        "high",
    ),
    "r090": (
        "Record each lot arriving with weight and quality grade, apply the price for that grade, and pay the farmer the same day.",
        "workflow",
        "The grade is captured by a human and the price is a lookup, 'apply grade-wise price formula and deductions'.",
        "high",
    ),
    "r091": (
        "Give a new joiner the right access in all our tools with the manager's approval, and remove everything the day they leave.",
        "workflow",
        "Access comes from stored 'entitlement bundles' resolved by role — a finite mapping in both directions.",
        "high",
    ),
    "r092": (
        "Track every laptop and phone from purchase to return, including warranty dates, and block the final settlement until it comes back.",
        "workflow",
        "A register with one hard gate, 'exit checklist blocking F&F until return'.",
        "high",
    ),
    "r093": (
        "Watch the tender portals for work we could bid for, check whether we're eligible, and put the deadlines on a calendar.",
        "workflow",
        "ADJUDICATED 2026-08-29 (was agent_workflow/low): WATCH-AND-ALERT plus extraction - parse each tender's criteria, compare against the fixed company profile, score, calendar. Criteria content varies per tender; the steps do not.",
        "high",
    ),
    "r094": (
        "Track each government order through delivery, inspection and bill submission, and chase whichever desk is sitting on the payment.",
        "workflow",
        "Stages are named and finite, 'stage-wise tracking (bill section, audit, treasury)', with an ageing escalation ladder.",
        "high",
    ),
    "r095": (
        "Track every export shipment until the money is realised and close it with the bank before the deadline.",
        "workflow",
        "A matcher plus a regulatory clock, 'compute outstanding and days to RBI limit -> alert before lapse'.",
        "high",
    ),
    "r096": (
        "Track each import from the supplier's dispatch to our warehouse, work out the duty, and warn me before demurrage starts.",
        "workflow",
        "Duty is a tariff lookup, 'compute duty from HS code and valuation', and demurrage is a 'free-time clock'.",
        "high",
    ),
    "r097": (
        "Collect field data from our beneficiaries even without signal, check it, and produce the report each donor wants.",
        "workflow",
        "Each donor's definitions are known up front, 'map to each donor's indicator definitions' via a stored mapper.",
        "high",
    ),
    "r098": (
        "Run our CSR grants - partner checks, milestone payments, utilisation certificates and the annual filing.",
        "workflow",
        "A checklist and a payment gate, 'milestone verification -> disbursement approval and release'.",
        "high",
    ),
    "r099": (
        "Track when each new hire's probation ends, get the manager's assessment before that, and issue the confirmation or extension letter.",
        "workflow",
        "Exactly three enumerated outcomes — 'generate confirmation/extension/exit letter'.",
        "high",
    ),
    "r100": (
        "Assign the training each role must have, track completion and expiry, and stop anyone working whose certificate has lapsed.",
        "workflow",
        "A stored matrix, 'resolve mandatory training matrix by role and location', with one blocking rule.",
        "high",
    ),
    "r101": (
        "Run the whole appraisal cycle - self assessment, manager review, normalisation, increment and letters - and chase every stage.",
        "workflow",
        "The evidence names it: 'cycle state machine' with fixed stages end to end.",
        "high",
    ),
    "r102": (
        "Drive each rooftop solar job through the electricity board approvals, net metering, inspection and the subsidy claim.",
        "workflow",
        "A long but finite stage chain, 'submit and poll status -> feasibility approval -> ... -> subsidy claim filing', with ageing alerts.",
        "high",
    ),
    "r103": (
        "Compare each solar site's actual generation against what it should have produced, and raise a maintenance ticket with the loss in rupees.",
        "workflow",
        "The comparison is a formula ('compute performance ratio and expected output') and the fault classes are listed — shortfall, string outage, soiling.",
        "low",
    ),
    "r104": (
        "Track every buyer sample through its stages with their comments and approval dates, so production isn't squeezed.",
        "workflow",
        "Stages are an industry-standard closed list, 'proto, fit, size set, PP, TOP', with a revision loop.",
        "high",
    ),
    "r105": (
        "Issue material to job workers on a challan, track what comes back as finished goods and waste, and reconcile the balance.",
        "workflow",
        "Arithmetic against a standard, 'compute yield and wastage vs norm -> flag deviant workers'.",
        "high",
    ),
    "r106": (
        "Route every deviation and change through investigation and approval, and don't let a batch be released while anything's open.",
        "workflow",
        "An approval chain with a hard gate, 'block release while open -> release checklist verification'.",
        "high",
    ),
    "r107": (
        "Collect the sales and stock statements from my stockists, work out their scheme and breakage claims, and issue the credit notes.",
        "workflow",
        "Claims are validated against a stored 'scheme policy engine'; the open part is ingesting 'stockist statements in any format', an extraction step.",
        "low",
    ),
    "r108": (
        "Turn our logged hours into client invoices with the right rates, separate retainer from extra work, and show me the burn mid-month.",
        "workflow",
        "Rate-card arithmetic with a threshold, 'apply rate card and retainer allowance -> flag overage and non-billable'.",
        "high",
    ),
    "r109": (
        "Put together each client's monthly report from all our tools with a written summary and send it on schedule.",
        "workflow",
        "Metrics come from a per-client mapping and deltas are arithmetic; 'draft commentary on notable changes' is generation inside a fixed chain.",
        "low",
    ),
    "r110": (
        "Turn a qualified opportunity into a proposal and engagement letter with the fee worked out, approval for discounts, and e-signature.",
        "workflow",
        "Scope comes from a catalogue with stored effort norms — 'build scope from service catalogue -> effort estimate by role -> fee computation with floor rates'.",
        "high",
    ),
    "r111": (
        "Run our subscription billing - invoices, proration, retries and reminders when a card fails - and post it to the accounts.",
        "workflow",
        "A stated ladder with a terminal state, 'run retry and dunning ladder -> suspend on exhaustion'.",
        "high",
    ),
    "r112": (
        "Score each customer account on how much they're using the product and trigger the right follow-up before renewal is at risk.",
        "workflow",
        "The playbooks are three named options — 'trigger playbook (outreach, training, exec escalation)' — off a computed score.",
        "low",
    ),
    "r113": (
        "Build the guard roster for each site, fill absences from the reserve pool, verify attendance and bill the client on verified man-days.",
        "workflow",
        "A roster engine with one enumerated event, 'detect absence and auto-offer to reserve pool', then man-day arithmetic.",
        "high",
    ),
    "r114": (
        "Submit candidate profiles to each client in their format, chase feedback against the agreed time, and show me the funnel.",
        "workflow",
        "A submission ledger plus a clock, 'SLA clock on client feedback -> reminder ladder'.",
        "high",
    ),
    "r115": (
        "Watch the temperature in our cold rooms and vehicles, escalate until someone acknowledges a breach, and record what was done.",
        "workflow",
        "Threshold rules per product plus a stated 'escalation ladder' and a time-above-threshold impact calculation.",
        "high",
    ),
    "r116": (
        "Link every finished batch to its raw material lots and to the customers who got it, so I can scope a recall in minutes.",
        "workflow",
        "A graph traversal over recorded links, 'maintain one-up one-down chain -> trace backward to lots and forward to customers'.",
        "high",
    ),
    "r117": (
        "Run the rent cycle - invoice with the escalation in the lease, reminders with a payment link, late fees and deposits - and flag renewals.",
        "workflow",
        "Every computation is lease-driven arithmetic; the open step is only 'read lease terms into a structured record'.",
        "low",
    ),
    "r118": (
        "Build the call sheet for each shoot day, confirm the crew and vendors, track spend against budget and settle everyone after.",
        "workflow",
        "Generated from stored data, 'generate call sheet from schedule and crew list', then budget-vs-actual arithmetic.",
        "high",
    ),
    "r119": (
        "Handle event registrations end to end - payment, QR badge, reminders, check-in at the door and attendance data for sponsors.",
        "workflow",
        "A linear chain of events, 'collect payment -> confirm with QR badge -> reminder cadence -> on-site QR check-in'.",
        "high",
    ),
    "r120": (
        "Spot members who've stopped coming, nudge them, and push renewals before their package expires.",
        "workflow",
        "A threshold against a baseline, 'detect attendance drop vs member norm', into a fixed nudge-and-renew ladder.",
        "high",
    ),
    "r121": (
        "Read our operations WhatsApp groups and shared inbox and turn each message into whatever it actually is - an order, a complaint, a payment claim - with an owner.",
        "agent_workflow",
        "It 'reads the operational WhatsApp groups' and decides 'the work it actually is' from unbounded group chatter, extracting different entities per message — the per-message action cannot be listed in advance.",
        "high",
    ),
    "r122": (
        "Put together my daily and weekly management pack from all our systems, with variance against plan and a note on what moved.",
        "workflow",
        "Metrics have 'single definitions' and variance is arithmetic; only 'draft commentary' is generative, and it sits at the end of a fixed pull.",
        "low",
    ),
    "r123": (
        "Take the documents that arrive by email, WhatsApp and scanner, pull out the details, check them and file them where they belong.",
        "workflow",
        "ADJUDICATED 2026-08-29 (was agent_workflow/low): 'field extractors per type' concedes the types are enumerated - classify into a named list, branch to the type's extractor, validate, file. Branches drawn in advance.",
        "high",
    ),
}
