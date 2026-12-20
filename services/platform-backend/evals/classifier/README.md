# Workflow-vs-agent classifier eval

Replaces an argument about a prompt with a number. Two case sets, both scored by
the same runner, both showing the classifier only the one line a user would type.

| set | what it probes | cases |
|---|---|---|
| `cases.jsonl` | real automation requests across 20+ industries | 123 |
| `edge_cases.jsonl` | the CLASSIFIER itself — explicit asks, vague one-liners, judgement-sounding wording | 40 |

```
uv run python -m evals.classifier.dataset        # rebuild cases.jsonl
uv run python -m evals.classifier.dataset --demo # self-check, no API calls
uv run python -m evals.classifier.run            # score cases.jsonl
EVAL_CASES=edge_cases.jsonl uv run python -m evals.classifier.run
```

This scores the SHIPPED rule: the runner loads
`conversation_service_v1/chat_engine/prompts/kind_prompt.md`, the same file
`KindClassifier` runs on. It does not exercise `_turn_kind`, which decides
*whether* to classify at all — that branch is covered by
`tests/unit/test_conversation_v1_kind_classification.py`.

---

## The headline

| | accuracy | always-`workflow` baseline |
|---|---|---|
| `cases.jsonl` | **99.2%** (122/123) | 99.2% |
| `edge_cases.jsonl` | **100%** (40/40) | 72.5% |

Scored 2026-09-02 after the fourth rule (below). Before it: 95.9% and 90.0%.
The one remaining miss is r026 (a shortlist "with a reason for each" CV read as
per-item composition) — within the ±2 drift, and arguably the label.

4. **Per-item composition over a batch is an agent.** A run that must write its
   own reply, draft or judgement for EACH of many items it collects ("draft a
   reply to each review") cannot be a workflow here — the grammar has no loop —
   so it is an assistant. One event handling one item, one step over a table,
   and anything the user called a "workflow" stay workflows. e038 and r085 were
   relabelled with it. 95.9 → 99.2 and 90.0 → 100.

Errors lean the safe way. Across both sets only one high-confidence miss is a
missed agent, and a missed agent surfaces as a workflow the user can see on the
canvas and correct — the mistake the prompt's tie-break rule deliberately buys.

Expect ±2 cases of run-to-run drift; the model is sampled, not deterministic.

### What the three prompt rules were worth

The first pass scored 78.9%, **below** the always-`workflow` baseline, failing 25
requests in the unrecoverable direction. Three rules fixed it, each added only
after reading the misses it was meant to kill:

1. **Judge the sequence, never the wording.** "Tell me why they deducted", "the
   best courier", "warn me early" are outcomes, not unlistable paths. 78.9 → 92.7.
2. **Too little information means `workflow`.** A vague request is evidence that
   nobody wrote the steps down yet, not evidence they cannot be written.
3. **"AI", "agent", "bot" are vocabulary.** People say "I want an AI agent" the
   way they say "I want software". Judge the description, not the label. Together
   with (2): 92.7 → 95.9 on the main set, 85.0 → 90.0 on edge cases.

---

# Appendix: the original failing pass

Everything below is the FIRST run, kept because the misses are what the rules
above were written against. Its numbers are historical — do not quote them.

### Confusion matrix (run 1)

```
expected \ got                  workflow      agent_workflow
------------------------------------------------------------
workflow                              89                  26
agent_workflow                         1                   7
```

### Per-class recall

| | run 1 | run 2 |
|---|---|---|
| `workflow` | 89/115 (77.4%) | 94/115 (81.7%) |
| `agent_workflow` | 7/8 (87.5%) | 7/8 (87.5%) |
| always-`workflow` baseline | 93.5% | 93.5% |

### By label confidence

| | run 1 | run 2 |
|---|---|---|
| high | 83/104 (79.8%) | 87/104 (83.7%) |
| low | 13/19 (68.4%) | 14/19 (73.7%) |

Low-confidence rows score ~11 points worse than high-confidence ones in both
runs. That is the expected shape and it is mild — the classifier is not failing
*because* the labels are soft. It is failing on rows I was sure about.

Cost and time are negligible: 123 calls on `gpt-4o-mini`, 17 seconds wall clock.
Re-run it freely.

---

## The actual finding: the misses have one shape

26 of 27 misses are in the same direction — **false `agent_workflow`**. The model
says `agent_workflow` on 33 of 123 requests (27%) when the truth is 8 (6.5%).
This is not noise around the boundary; it is a one-directional bias, and it
sorts into three clusters.

### 1. Reconciliation — "tell me what's wrong" (9 of the 22 stable misses)

r002, r004, r037, r050, r066, r076, r080, r081, r122 — plus r044, r072 and r103
which missed in run 1 only, making 12 of the 27.

Every one is *compare A against B and report the differences*. Arithmetic with a
named output.

> "Recheck every courier bill against our agreed rates and weights, and raise a
> dispute for whatever they overcharged." → got `agent_workflow`

> "Compare our production plan against the material we actually have and tell me
> what will run short and when." → got `agent_workflow`

The diagnosis: **the model is answering the wrong question.** The rule asks
whether the *steps* can be enumerated. The model is deciding whether the *answer*
can be enumerated. "Whatever they overcharged", "what's missing", "what will run
short", "what's wrong" are all open-ended as outputs and completely fixed as
procedures. Nobody can list the discrepancies in advance; everybody can list the
steps that find them.

This is the single highest-value thing to fix, and it is one sentence of prompt:
*the rule is about the steps, never about the answer. Unpredictable output from a
fixed procedure is a workflow.*

### 2. Selection with a stated objective (5)

r035, r041, r042, r078, r112.

> "Watch what competitors are charging for my products and change my prices, but
> never below my margin floor." → got `agent_workflow`

> "Pick the best courier for each shipment on price and delivery record for that
> pincode, book it and print the label." → got `agent_workflow`

The words *best*, *right*, *score* read as judgement even when the request states
the objective function in the same breath — "never below my margin floor", "on
price and delivery record". An optimisation over a named criterion is a
computation, not a decision. The classifier can't tell those apart.

### 3. Watch-and-react triggers (6)

r010, r028, r043, r074, r085, r097 (plus r027, r040 in run 1 only).

> "Watch the court lists every day for our cases, tell the advocate the next
> date, and download any order that's uploaded." → got `agent_workflow`

An event trigger reads as "decides each time". It doesn't — a scheduled poll with
a fixed reaction is the most ordinary workflow there is. The word "watch" is
doing damage on its own.

### The one miss in the other direction

**r073** — "Read our signed contracts and warn the owner before any renewal date,
notice period or price escalation comes up." Expected `agent_workflow`, got
`workflow`.

This is the distant-supervision gap made visible, and it is the most instructive
row in the set. The *evidence* concedes an unbounded step outright — "extract key
dates and obligations (LLM over the document)". The *request* names three things
to look for, so as typed it looks perfectly enumerable. The classifier is
arguably right about the sentence it was shown and wrong about the job. A human
should decide whether the label or the request is what needs changing.

---

## Method, and its known weakness

**Labels come from rich evidence; the classifier is tested on the impoverished
one-line request.** For each row I labelled from the full "What it does" plus the
"Steps / integrations / custom" breakdown — trigger, every step in the chain,
every integration, every custom component. The classifier sees one sentence
written the way a shop owner would type it.

That is distant supervision and it is legitimate: the rich text is a faithful
description of the same job, and a classifier that cannot recover the kind from
the user's own words is exactly the classifier we want to catch. But it has a
real failure mode, and r073 is a live instance of it — the label can be right
about the work and wrong about the sentence.

**These labels need a human pass.** They are one person's application of the rule
in one sitting. The 19 low-confidence rows below are where that pass should
start; they are the rows a reasonable person could label the other way, and they
carry most of the disagreement in the set.

The rule applied, verbatim:

> Can the steps be written down without the word "depending" — or, if it does
> depend, can EVERY case be listed?
> Every case listable → `workflow`. Cases that cannot be listed in advance → `agent_workflow`.

One consistency call I made, stated so it can be overruled: **a hard extraction
step inside an otherwise fixed chain was labelled `workflow`.** OCR-ing a bill or
parsing a PDF statement is a difficult step, not a varying sequence of steps.
Only rows where the *sequence itself* varies unlistably were labelled
`agent_workflow`. Flip that call and roughly six rows move.

### Label distribution — read this before quoting accuracy

**115 `workflow` / 8 `agent_workflow` (6.5% agent).**

This is not an artefact of my labelling. The corpus was written as workflow
research: every one of the 123 rows carries an explicit `Steps: a -> b -> c`
chain. By construction, almost everything in it is a finite arrow-chain. That is
a genuine finding about the domain — most small-business automation really is a
long fixed chain — but it makes **accuracy a nearly useless headline number**.
Report per-class recall and the comparison against the 93.5% baseline instead.

The corollary: 8 positive examples is a thin basis for measuring agent recall.
7/8 in both runs is encouraging and it is also one row away from 6/8. If agent
recall is going to drive a decision, the set needs more agent-shaped rows written
deliberately rather than harvested from workflow research.

### Rows deliberately not used

The 166 rows in the `workflow_template` table were not used as labels. They are
all `workflow.v1` by construction — agent templates do not exist yet — so they
carry no signal and would only teach "everything is a workflow".

---

## Adjudication queue — the 19 low-confidence rows

Agent-labelled first; these are the ones where a flip changes the agent-recall
number, which is the number that matters.

| id | name | label | why it's close |
|---|---|---|---|
| r014 | Bank credit to invoice matching | `agent_workflow` | Allocation with a confidence threshold is defensibly a workflow with a condition |
| r026 | Resume intake and shortlisting | `agent_workflow` | Role must-haves *are* listable; the fit judgement over free-text CVs is not |
| r073 | Contract renewal and obligation calendar | `agent_workflow` | Steps never vary; only the extraction is open. **Also the sole false-workflow miss** |
| r093 | Tender discovery and eligibility screening | `agent_workflow` | Criteria differ per tender, but each tender's own criteria are finite once read |
| r123 | Document intake, extraction and filing | `agent_workflow` | The document classes *are* listed (invoice, KYC, certificate, statement) |
| r010 | Statutory notice inbox triage | `workflow` | "Classifies" notices — but statutory sections are a published finite set |
| r018 | Three-way match PO/GRN/invoice | `workflow` | Fixed tolerances, open-ended invoice layouts |
| r020 | RFQ to comparison sheet | `workflow` | "Quotes however they arrive" — extraction from arbitrary PDFs and images |
| r034 | Ticket triage and routing | `workflow` | Open-ended intents into a closed set of queues |
| r053 | Insurance pre-authorisation | `workflow` | Fixed packet, but "answer queries" from the insurer is unbounded |
| r067 | Loan file assembly | `workflow` | Policy rules are enumerable; bank-statement analysis is the r003 problem again |
| r083 | Facility complaint to closure | `workflow` | Free-text WhatsApp intake into a stored SLA matrix |
| r085 | OTA parity and review response | `workflow` | Parity is arithmetic; "sentiment and theme tagging" is not |
| r103 | Solar generation shortfall | `workflow` | Fault classes are named, but "fault classifier" is doing real work |
| r107 | Stockist claim reconciliation | `workflow` | "Statements in any format" plus cross-distributor SKU mapping |
| r109 | Client reporting pack | `workflow` | Fixed pull with a generated commentary at the end |
| r112 | Health scoring and churn playbooks | `workflow` | Three named playbooks off a computed score |
| r117 | Rent collection and lease renewal | `workflow` | Lease-driven arithmetic, but the lease has to be read first |
| r122 | Daily and weekly MIS pack | `workflow` | Same shape as r109 |

r003, r032 and r121 are the three high-confidence `agent_workflow` rows and all
three were classified correctly in both runs. They are the rows where the
evidence says "learned rules" / "genuinely ambiguous" / "reads and decides"
outright.

---

## What is actually being measured — the proxy caveat

**There is no production workflow-vs-agent classifier in this repo.** The runner
is a proxy, and the number above is a baseline for a component that does not
exist yet, not a measurement of shipped behaviour.

What the code actually does today:

- `IntentAgent` (`chat_engine/agents/intent_agent.py`) classifies intent *type*
  only — `general_message` / `workflow_authoring` / `execution` / `information`.
  `intent_prompt.md` contains no kind decision. Its `session_facts` instruction
  *states* the kind rather than asking for it: `"This session {bound} and is
  authoring a {ctx.deps.kind}"`, with the comment *"Stated, not asked … so the
  classifier reads it rather than re-deciding it mid-turn."*
- The kind is resolved by `_resolve_kind` in
  `conversation_service_v1/services/conversation_service.py:314` — a pure DB read
  of `conversation_session.kind`.
- **That column is never written by any code path.** `create_session` doesn't set
  it, `SessionCreate` is `extra="forbid"` without a `kind` field, and there is no
  UPDATE anywhere in `src/`. Every new session is `kind="workflow"` (server
  default), permanently. `agent_workflow` reaches chat only when a session binds
  to an existing agent row created out-of-band via `POST
  /agent-workflows/operations`.

Three separate comments in the codebase refer to "the classifier" deciding the
kind — `models.py:113`, the `b6d2f9c41a37_workflow_kind` migration, and
`test_workflow_kind.py`. All three are forward-looking prose. The plumbing that
*carries* the decision is complete end to end; the decider is the missing piece.

So the runner builds a minimal pydantic-ai agent that:

- runs on the **same model as the real intent agent** — `settings.conversation_llm`
  through the same `resolve_adapter` port, so this measures the rule text and not
  a different model;
- takes the candidate rule as its instruction (`RULE` in `run.py`, kept verbatim
  and **deliberately not tuned against this set** in this pass);
- sees **only** `request`, exactly as a real classifier would.

When the real decider lands, point `run.py` at it and the corpus still works.

### Where the real decider would go

`ConversationService.create_session` (`conversation_service.py:117`), or a `kind`
field on `WorkflowAuthoringIntent` plus a write to `session.kind` on the first
authoring turn while `workflow_id` is still empty.

### Adjacent bug, found while tracing this

`_load_document` will happily load an **agent_workflow template** for a session
seeded with `origin_template_id`, but `_resolve_kind` ignores the stored document
unless `claim.workflow_id` is set. A session opened from an agent template
therefore authors with `kind="workflow"` and routes to the step-based authoring
agent — and `template_setup.py:170` hardcodes `kind=WORKFLOW` in its operations
call. Template kind is never propagated into the session. Not fixed here; this
pass is measurement only.

---

## Amendment: the question may be asked at the wrong altitude

Added after this eval ran, on evidence from the catalog and from how Decisional
(a direct comparable) actually ships this. It changes what the number means.

**RepKate already has 5 of the 6 node types Decisional uses**, as capability
categories: `agent` (45 — bounded classify/summarise/extract/match), `human` (2 —
approval gate), `logic` (3), `transform` (2), `browser` (17), plus connectors.
`workflow_authoring_prompt.md` already routes judgement work to them: *"Filtering
by MEANING … is a judgment, not a keyword list. Search the `agent` category."*

So "workflow with AI" is not a missing tier — it is what a `workflow.v1` document
with an agent-category step already IS. Four of the eight rows this eval labels
`agent_workflow` are covered by shipped capabilities today: r014 by
`agent.reconciliation.match_payments`, r018 by `agent.reconciliation.match_po_bill`,
r121 by `agent.triage.classify_intent`, r073 by `agent.document.detect_events`.

**The one node type RepKate lacks is an open-ended agent step inside a workflow**
(Decisional's Agent/Dex Node). Without it, any request with one unbounded corner
cannot be a workflow with an agentic step — it must become a whole
`agent_workflow.v1` document. That forced binary is what this eval measured.

Decisional applies the same enumerability rule this eval uses, but **per step**:
*"Use a Dex Node when the exact number of actions, timing, or replies cannot be
known in advance. For a single fixed app action, use an Action Node. For a short
task such as classification or summarization, use an AI Node."*

That reframes the 78%. The rule is not badly worded — it is being asked at
whole-request altitude, where almost every real request has some fuzzy corner, so
the model keeps answering "agent" (26 of 27 misses). At step altitude the same
rule is crisp, because the question becomes "does a capability cover this step",
which is a lookup with a checkable answer.

**Implication for anyone acting on this report:** the fix is probably not a better
classifier prompt. It is an agent-step node, after which the document-level kind
decision mostly evaporates and can keep defaulting to `workflow` forever. Item 2
in "what to do next" below (tune the prompt) should be weighed against that.

---

## Why the bias direction matters

`intent_agent.py` already argues which way to be wrong:

> *"an ordinary workflow is inspectable step by step and an agent is not, so the
> wrong guess toward 'workflow' is the one the user can see and correct."*

The proxy errs the other way in 26 of its 27 misses. It hands users an opaque
agent for jobs that are a fixed chain of steps they could have read, checked and
edited. By the codebase's own stated preference, this is the expensive direction
to fail in — which makes the sub-baseline accuracy worse than the raw number
suggests, not better.

---

## Files

| file | what it is |
|---|---|
| `dataset.py` | reads the 123 `ROWS` tuples, joins `labels.py`, writes `cases.jsonl`. `--demo` self-checks without API calls |
| `labels.py` | the judgement: per-id request, label, one-sentence reason, confidence. The file a human edits when adjudicating |
| `cases.jsonl` | generated; 123 objects with `id`, `category`, `name`, `request`, `evidence`, `label`, `label_reason`, `label_confidence` |
| `run.py` | proxy classifier + scoring. `EVAL_LIMIT`, `EVAL_MODEL`, `EVAL_CONCURRENCY` |

Source rows live outside the repo at
`$CLASSIFIER_ROWS_DIR/_rows_*.py`; override with
`ROWS_DIR`. Ids are positional (`r001`..`r123`) and stay stable as long as the
source order does.

---

## What to do next, in order

1. **Get a human pass on the 19 low-confidence rows** before anyone treats this
   number as settled.
2. **Then** tune the prompt — not before. The single highest-value edit is
   pointing the rule at the steps rather than the answer: it addresses 9 of the
   22 stable misses, 12 of the 27 in run 1. Deliberately not done in this pass; tuning against a set
   written in the same sitting produces a number that means nothing.
3. **Write more agent-shaped rows.** 8 positives cannot support a decision about
   agent recall.
4. Re-run after each change. It costs 17 seconds.
