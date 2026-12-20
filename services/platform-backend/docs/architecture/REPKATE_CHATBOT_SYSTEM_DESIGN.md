# Chat-Driven Workflow Builder — System Design

**Status:** Design proposal (greenfield — "how we'd build it from scratch"). Companion to
`CHAT_CASE_WORKFLOW_AUTHORING.md` (canonical authoring contracts) and `CHAT_CASES.md`
(case catalog). Derived from the Zapier/Pipedream comparison and the closed eval record in
`CHAT_CASE_WORKFLOW_AUTHORING.md`. Where this doc and those disagree, the case docs win —
this is the architectural narrative that ties their findings together.

---

## 1. The Problem

Non-technical users build workflow automations through conversation. They describe what
they want in plain English, the system builds it, they edit it through chat, and publish
when ready. The system must never silently misinterpret intent, fabricate values, or ship
a workflow the user didn't actually approve.

## 2. Requirements

### Functional
- NL → create a full workflow
- NL → edit a workflow (add / remove / move / rename / condition / connect / replace steps)
- NL → schedule + input management
- Ask when ambiguous, never guess
- Confirm before destructive/impactful actions
- Block publish until the draft is valid, connected, and tested

### Non-functional
- **One interpretation per message** (no LLM re-interpretation downstream)
- Fast + cheap for simple edits (no gratuitous second LLM call)
- Safe: never silently drop a condition, never fabricate a value
- Versioned: immutable drafts, undo, publish the exact reviewed version
- Atomic: one message → one all-or-nothing version

### Constraints
- LLM cost, latency, and imperfect accuracy (~90% on the locked model — design for the tail)
- Finite capability catalog
- Users type typos, vague terms, polite fluff, and multi-intent messages
- One atomic plan per user message

---

## 3. Core architecture principle

> **Interpret intent exactly once, into a typed atomic plan. Everything downstream either
> executes it deterministically or fills a bounded slot — nothing re-interprets.**

The right axis is NOT "one LLM vs two" — it's **how many times intent is interpreted, which
must be exactly one.** The count of model calls is free; a second call is fine *as long as
it is bounded execution, not a second interpreter.*

- The **Interpreter** (chat LLM) is the only component that resolves intent. It reads the
  conversation and emits a typed plan.
- The **Composer** (a second LLM) is **not** a second interpreter. It is a bounded
  slot-filler/author that runs only for genuinely open-ended work (create / refine) or to
  fill a specific unresolved slot (pick a capability, wire a `$ref`) inside an
  already-decided plan. It never sees the conversation and never changes the operation set.

This is the fix for the whole bug class (`reply_hello` unconditional, `retry →
update_schedule`, `add_step → null-id`): every one came from a second component
re-deriving intent from a lossy prose handoff.

---

## 4. Context contract (who gets what)

Two different things get called "context." Keeping them separate dissolves most of the
architecture's hard questions.

| Context | What it is | Who may use it |
|---|---|---|
| **Intent context** | The conversation — what the user wants, cumulative across turns | **Only the Interpreter.** No other component. |
| **World context** | Current workflow JSON, capability catalog, connection + version state | Pulled *by reference* by whoever needs it (compiler, composer, gate). |

Rules:
- The **Composer receives the typed plan + world context, NEVER the conversation.** If the
  composer ever seems to "need" the conversation, the plan is incomplete — fix the plan,
  don't pipe history.
- **World context is retrieved deterministically, not "handed" through the chat layer.** The
  compiler loads the pinned workflow version; the composer loads the catalog shortlist.
- The single exception is `create_workflow`: it gets the create utterance + any clarified
  constraints (still not the full history) because there is no existing workflow to patch.

---

## 5. System components (end to end)

```
USER MESSAGE
    │
    ▼
┌──────────────────────────────────────────────────────────────┐
│ INTERPRETER  (LLM #1 — the ONLY intent resolver)              │
│  in:  conversation + world summary + persisted pending plan   │
│       + deterministic GATE verdict (authoritative)            │
│  out: exactly ONE tagged outcome (discriminated union, §6):   │
│       action(plan) | answer | clarification | blocked         │
│       | needs_confirmation | unbuildable | duplicate          │
└───────────────────────────────┬──────────────────────────────┘
                                │ action(plan)
                                ▼
┌──────────────────────────────────────────────────────────────┐
│ DETERMINISTIC GATE  (no LLM — authoritative, runs before build)│
│  permissions · connection status · duplicate detection        │
│  · in-flight status · data-availability (K3 lineage)          │
│  → any non-"ok" verdict is relayed by the interpreter, never   │
│    inferred by it                                              │
└───────────────────────────────┬──────────────────────────────┘
                                │ ok
                                ▼
┌──────────────────────────────────────────────────────────────┐
│ MUTATION COMPILER  (pure, no LLM)                             │
│  verify pinned base version → resolve existing IDs → allocate  │
│  local-key IDs → apply operations in order → rewrite local     │
│  refs in params/when/routes → derive affected_step_ids         │
│  → hand bounded slots to the Composer if unresolved            │
└───────────────────────────────┬──────────────────────────────┘
                    ┌────────────┴────────────┐
          unresolved slots               fully resolved
                    │                         │
                    ▼                         │
┌──────────────────────────────┐             │
│ COMPOSER (LLM #2 — bounded)  │             │
│  ONLY: create · refine ·      │             │
│  capability pick · $ref wiring│             │
│  in: typed plan + world       │             │
│  NEVER: conversation, op set, │             │
│  unrelated steps              │             │
└──────────────┬───────────────┘             │
               └────────────┬────────────────┘
                            ▼
┌──────────────────────────────────────────────────────────────┐
│ VALIDATE ONCE → SAVE ONE VERSION  (all-or-nothing)            │
│  catalog + refs + conditions + type/order assignability        │
│  fail/ambiguous → persist plan as pending, save NO mutations   │
└───────────────────────────────┬──────────────────────────────┘
                                ▼
┌──────────────────────────────────────────────────────────────┐
│ PUBLISH  (deterministic, no LLM)                              │
│  connectors connected? · inputs present? · refs resolve?       │
│  · MANDATORY test of affected subgraph on sample data          │
│  → all pass → publish exact reviewed version                   │
└──────────────────────────────────────────────────────────────┘
```

---

## 6. The Interpreter output contract (discriminated union)

The interpreter returns exactly **one** of a small set of mutually-exclusive, `kind`-tagged
outcomes — never a bag of independently-nullable fields. This makes "no decision / blank"
a **schema validation error**, not a prompt rule the model can ignore. (Measured: this
schema change alone moved the locked model from ~80% to ~90%.)

```
Outcome =
  Action        { kind:"action", plan: WorkflowAuthoringPlan }
  Answer        { kind:"answer" }                       # resolves the pending plan
  Clarification { kind:"clarification", question }       # genuinely ambiguous/vague
  Blocked       { kind:"blocked", blocker }              # RELAYED from the gate, never inferred
  Confirm       { kind:"confirm", question }             # risky/impactful → ask first
  Unbuildable   { kind:"unbuildable", reason }           # nothing produces the needed data / cap unsupported
  Duplicate     { kind:"duplicate" }                     # equivalent step already exists
```

Do **not** add a self-reported confidence field: measured to be uncalibrated (never fires
"low," confidently wrong when it fails).

---

## 7. The atomic plan is THE unit (not N separate tools)

One user message → one `WorkflowAuthoringPlan` → one immutable version. The plan may carry
1..n ordered operations; simple edits are just a single-operation plan. There is no
"individual tool call that half-applies."

```
WorkflowAuthoringPlan {
  base_workflow_version_id                     # pinned; stale → validation_failed
  operations: [ AuthoringOperation, ... ]      # ordered, applied atomically
}

AuthoringOperation =
  InsertStep     { local_key, capability_ref?, when?, params: {name: Binding | MISSING(question)} }
  ConnectSteps   { source: StepRef, source_path: DataPath|MISSING, target: StepRef, target_param }
  ReplaceStep    { target: ExistingStep, capability_ref, params, preserve_id_and_position: true }
  RemoveStep     { target: ExistingStep, dependent_policy: ask | rewire | cascade }
  MoveStep       { target, placement, anchor }
  Rename         { target?, name }
  UpdateStepParams { target, params }          # literals / templates / explicit refs
  SetSchedule / EditInputs / Refine
```

- `when` is a **field carried as data**, never prose — no downstream component can drop it.
- Every unknown required value is an explicit `MISSING(question)`, batched into ONE
  clarification card, never guessed or asked serially.
- Existing steps use stable IDs; new steps use plan-local keys the compiler rewrites to
  permanent IDs **before persistence** — no local key ever appears in saved JSON.
- **Atomicity:** the compiler applies the whole plan to an in-memory copy of the pinned
  base, validates the complete candidate, and saves exactly one version. Any clarification
  or validation failure persists the plan as *pending* and saves **none** of it.

---

## 8. The Deterministic Gate — state is relayed, never inferred

The eval's infer-vs-gate proof: the model **fails reliably** when asked to judge state
itself, and **passes reliably** when a deterministic gate hands it the verdict to relay
(it even held the line when the user said "just do it anyway, override it"). Therefore:

**These are NEVER the model's judgment — a deterministic gate computes them before build,
and the interpreter only relays the verdict:**

| Gate check | Verdict on failure |
|---|---|
| User's role permits this edit/publish? | `permission_denied` |
| Capability in catalog? | `capability_unavailable` |
| Required account connected / not expired? | `connection_required` |
| An equivalent step already exists? | `duplicate` (→ confirm) |
| An edit is already in-flight for this workflow? | in-progress (→ wait) |
| **Data-availability (K3):** does any trigger/step on this path actually *produce* the field a `when`/binding reads? | `unbuildable` (→ ask / switch trigger) |

The gate verdict is passed into the interpreter prompt as **authoritative input**: if a
verdict is present and ≠ "ok", relay it; never override it.

---

## 9. Data lineage (the K3 fix) + trigger-first create

A syntactically valid step reference is **not** sufficient. The gate must confirm that some
producer on the execution path actually emits the field the `when`/binding reads. A
schedule-triggered workflow referencing "incoming message" must fail with `unbuildable`
and offer to switch the trigger — even though the ref parses fine.

**Trigger-first create** prevents the class structurally: a create pins the trigger kind
(schedule vs message/webhook vs manual) up front, so you can't later attach
"if the incoming message…" logic to a schedule trigger.

---

## 10. The Composer (three cases only)

The composer is bounded execution, not interpretation. It runs only when something is
genuinely unresolved:

1. **create_workflow** — open-ended domain reasoning (e.g. "build me a GST filing flow").
   Gets the create utterance + clarified constraints; picks capabilities; builds the full
   draft.
2. **refine** — whole-doc reasoning ("improve error handling across the workflow").
3. **bounded mapping slot-fill** — for a specific inserted/affected step whose
   `capability_ref` or `$ref` wiring the interpreter didn't already supply. Scoped to the
   compiler-derived `affected_step_ids`; the existing-unrelated-steps guard still applies.

**Conditions are NOT a composer case.** The interpreter emits `when` as data and it is
never dropped (proven across every model in the eval). A conditional add is one
interpretation + deterministic build.

The composer receives the **typed plan + world context, never the conversation.**

---

## 11. Mapping & transformation ladder

Mappings belong to the **consumer step's input parameters** and persist as map.v1 refs on
permanent IDs. The mapping decision ladder is fixed:

```
source output -> target input
  exact/assignable type        -> direct $ref
  simple composition/fallback  -> $template / $coalesce
  deterministic shape change   -> explicit transform.jsonata@v1 STEP
  semantic transformation      -> explicit AI capability STEP
  missing or ambiguous          -> clarification card
```

**Transformations are visible workflow steps, never hidden behavior inside the composer.**
The runtime only ever executes finalized JSON — it never resolves authoring-local IDs and
never asks an LLM to repair a mapping.

---

## 12. Reference & dependency management

Workflow steps are connected by `{$ref}` data references. Any edit that inserts, removes,
replaces, or moves a step can silently break those references. Every case in
`CHAT_CASES_LIST` is classified by its reference impact.

### 12.1 Impact types

**Type A — Consumer rewiring (insert between existing steps)**

When a new step is placed between two existing steps, the downstream step still references
the ORIGINAL step — not the new one. This is never silently fixed; the user (or the plan)
must explicitly wire the new step to the consumer.

```
Before:  A → B (B reads A.output)
Insert C between A and B
After:   A → C → B (B STILL reads A.output — not C.output)
         B must be explicitly rewired to C.output
```

**Cases:** #3 add step, #8 add condition, #9a insert transformer.
**Handling:** Explicit `ConnectSteps` operation. Never auto-rewire.

**Type B — Producer removal (remove a step that others depend on)**

When a step is removed, every step that reads its output loses its data source.

```
Before:  A → B (analysis) → C (slack reads B.output.summary)
Remove B
Broken:  A → C (C reads B.output.summary — B doesn't exist)
```

**Cases:** #5 remove step, #4a replace capability.
**Handling:** Ask — rewire dependents to previous step / cascade remove dependents / cancel.

**Type C — Output schema change (replace capability)**

Replacing a step's capability changes what fields it produces. Downstream consumers
reference fields that may no longer exist.

```
Before:  step uses slack.send_message → output: {ts}
Replace with email.send_message → output: {message_id}
Broken:  downstream step reads slack.output.ts — no longer exists
```

**Cases:** #4 edit step (capability change), #4a replace capability.
**Handling:** Block if downstream can't map; ask user to confirm downstream impact.

**Type D — Input removal (remove a workflow input)**

Removing a workflow input breaks every step that references `inputs.X`.

```
Before:  workflow has inputs.customer_email
Remove input.customer_email
Broken:  all steps with {$ref: "inputs.customer_email"}
```

**Cases:** #11 remove workflow input.
**Handling:** Block with list of affected steps; ask to remove input AND all refs.

**Type E — Circular reference (move a step)**

Moving a step can create a circular data flow if a step's consumer is placed before its
producer.

```
Before:  A produces data → B consumes A.output
Move B before A
Broken:  B reads A.output but A runs AFTER B — circular
```

**Cases:** #6 move step.
**Handling:** Block with the exact conflict; ask for a valid position.

**Type F — Compound changes (multiple operations with rewiring)**

A compound edit includes both structural changes and reference rewiring as part of the
same atomic plan.

```
User: "add analysis before Slack and wire it to Slack"
Plan: [InsertStep(analysis), ConnectSteps(analysis → slack)]
```

**Cases:** #4b compound edit, #9 connect steps.
**Handling:** Atomic plan with all operations; compiler applies in order.

### 12.2 The never-auto-rewire rule

**Inserting a step never automatically rewires adjacent references.** The user (or the
plan) must explicitly wire connections via `ConnectSteps`. Auto-rewiring would silently
change which step's output a consumer reads — a data-flow change the user didn't ask for.

**Removing a step never silently deletes dependents.** The user sees the impact and
chooses: rewire, cascade, or cancel.

### 12.3 Per-case reference impact matrix

| # | Case | Impact | What breaks | Handling | Confirm? |
|---|---|---|---|---|---|
| 1 | Create workflow | — | — | — | — |
| 2 | Create from template | — | — | — | — |
| 3 | Add step between steps | A | Downstream reads old step, not new | Explicit `ConnectSteps` | No |
| 4 | Edit step (literal) | — | — | — | — |
| 4a | Replace capability | C+B | Output schema + dependents | Block or ask rewire | Yes |
| 4b | Compound edit | F | Multiple refs | Atomic plan | No |
| 5 | Remove step (no deps) | — | — | — | — |
| 5 | Remove step (deps) | B | Dependents lose source | ask: rewire / cascade / cancel | Yes |
| 6 | Move step | E | Circular reference | Block with exact conflict | No |
| 7 | Rename step/workflow | — | IDs unchanged | — | No |
| 8 | Add condition between steps | A | Downstream needs `when` ref | Explicit wiring | No |
| 9 | Connect steps | F | Consumer input rewired | `ConnectSteps` operation | No |
| 9a | Insert transformer | A | Downstream reads old step | Explicit `ConnectSteps` | No |
| 10 | Set / change schedule | — | Top-level field | — | No |
| 11 | Remove workflow input | D | All steps referencing `inputs.X` | Block with affected list | Yes |
| 12 | Refine (cross-cutting) | F | Any step | Composer + validate | No |
| 13–18 | Management | — | Read-only / state toggle | — | — |
| 19–25 | Run operations | — | Read-only / state ops | — | — |
| 26–31 | HITL | — | Interaction flows | — | — |
| 32–34 | Control turns | — | Resume / cancel / undo | — | — |
| 35–36 | Query / discovery | — | Read-only | — | — |

### 12.4 Guard placement for reference validation

```
┌─ GATE (BEFORE build) ─────────────────────────────────────────────┐
│ Data-availability: does any producer on the path emit the field?  │
│ Duplicate: would this insert create a same-capability duplicate?  │
└────────────────────────────────────────────────────────────────────┘
                     │
                     ▼
┌─ COMPILE (AFTER build, BEFORE save) ──────────────────────────────┐
│ Every $ref resolves to a step that exists on the path              │
│ Every when.ref points to a logic.condition step                    │
│ Every local key is rewritten to a permanent ID                     │
│ No circular references                                             │
└────────────────────────────────────────────────────────────────────┘
                     │
                     ▼
┌─ PUBLISH (deploy gate) ───────────────────────────────────────────┐
│ All $refs resolve against the published workflow's actual steps    │
│ All required producers are present and connected                   │
└────────────────────────────────────────────────────────────────────┘
```

---

## 13. Guards & validation layers

```
┌─ GATE (deterministic, authoritative, BEFORE build) ─ §8 ─────────┐
│ permissions · capability · connection · duplicate · in-flight    │
│ · data-availability (K3 lineage)                                 │
└──────────────────────────────────────────────────────────────────┘
                     │ ok
                     ▼
┌─ COMPILE + VALIDATE (deterministic, AFTER build, BEFORE save) ───┐
│ conditional intent → conditional step present                    │
│ every when/binding ref → a producer that exists on the path      │
│ required inputs present · type/order assignable                  │
│ affected-consumer paths resolved (replace/remove/insert)         │
└──────────────────────────────────────────────────────────────────┘
                     │ pass
                     ▼
┌─ PUBLISH (deterministic) ─ §14 ──────────────────────────────────┐
│ connectors connected · inputs present · refs resolve             │
│ · MANDATORY test of affected subgraph on sample data             │
└──────────────────────────────────────────────────────────────────┘
```

Each guard runs where it can actually catch its problem. Nothing built by the composer
skips the compile+validate rail — both LLM and deterministic paths converge on **one**
validate-and-save boundary, so guarantees are identical regardless of who built the step.

---

## 14. Clarification & control flow (from a persisted operation, NOT re-interpreted history)

A pending plan is a **persisted operation-ledger record** (id, session, status, plan,
`final_message_id`), NOT something reconstructed from chat history. This is the fix for the
`retry → update_schedule` and broken-"Continue" bugs.

```
Clarification:
  Interpreter → Clarification("What channel?")  → persist plan as PENDING
  User: "#sales"
  → resolve the PENDING record (not re-parse history) → fill binding → re-run compiler

Multiple missing values (atomic plan):
  compiler collects all MISSING(question) → ONE multi-field card → one response fills all

Control turns (meaning comes from the persisted record):
  "Continue" → resolve pending op; nothing pending → say so honestly
  "Retry"    → re-run the failed job with its original inputs (structured, not re-interpreted)
  "Cancel"   → cancel the in-flight op
  "Undo"     → revert to previous immutable version (deterministic, no model)
```

**Anti-pattern (banned):** interpreting a control word by re-sending chat history to the
LLM and hoping it infers what's pending. The backend must *know* what's pending.

---

## 15. Publish flow (with mandatory test)

```
User: "publish it"
→ 1. Resolve the exact reviewed version (expected_version_id). Newer draft exists → block.
  2. Connectors connected? · required inputs present? · all refs resolve?
  3. MANDATORY: run an isolated test of the affected subgraph on sample data.
  4. all pass → publish the exact reviewed version → live
     any fail → block: "Connect Slack and Sheets first" / "Test failed at step 3: …"
```

Test-before-publish is the machine (not the user) catching wrong-but-valid output — the
biggest safety net Zapier/Pipedream have that a naive design omits.

---

## 16. Outcome catalog

Every mutation returns exactly one outcome — never "Something went wrong." Expected
outcomes are **return values, not exceptions** (`raise` = a real bug only).

| Outcome | When | Suggested chips |
|---|---|---|
| `draft_ready` | edit applied, new version saved | "Test it", "Publish", "Change something else" |
| `clarification_required` | a required field/threshold/target is unknown | the question's options |
| `connection_required` | capability needs an unconnected account | "Connect <provider>" |
| `capability_unavailable` | provider/action not in catalog | supported alternatives |
| `validation_failed` | patch produced an invalid doc | "Show the error", "Fix it for me" |
| `no_change` | benign no-op (value already set) | "Publish it", "Change something else" |
| `system_failure` | unexpected infra error only | "Retry" |

---

## 17. Model & prompt engineering

**Model config is part of the design, not an afterthought:**
- Locked model: **gpt-5-mini** (user choice; ~90% on the case suite, accuracy trade-off known).
- **Pin `reasoning_effort=low`.** Measured: `minimal` over-commits (skips gates, once
  dropped a `when`); `medium/high` deliberate into a blank `operation: null` on plain
  commands. `low` is the best band.

**Prompt shape (proven order of effectiveness):**
1. **Discriminated-union output schema** (§6) — the load-bearing correctness lever, far
   more effective than any system.md prose.
2. **Few-shot `message → {"kind": ...}` examples in the task prompt** — beat system.md
   prose for the residual gaps (polite fluff, unsupported capability, cross-workflow
   ambiguity). Keep them **connector-diverse** (not Slack-only) so the model generalizes
   the pattern, not the literal connector name (verified: generalizes to HubSpot/Notion/
   Gmail/Sheets at ~92%).
3. **Gate verdict as authoritative prompt input** — "if a verdict is present and ≠ ok,
   relay it; never override."
4. A full system.md restructure with verbatim worked examples produced **zero** measurable
   change — do not spend effort there; the schema + few-shots are the levers.

**Interpreter scope:** narrow — pick the outcome + fill the plan. Domain knowledge lives in
the composer's create/refine prompt, not the interpreter.

---

## 18. Cost model

| Operation | Interpretations | Composer? | Cost/message |
|---|---|---|---|
| Simple add/remove/move/rename/update/schedule | 1 | no | ~$0.0007 |
| **Conditional add** | **1** | **no** (interpreter emits `when`) | **~$0.0007** |
| Add step needing capability pick / `$ref` wiring | 1 | yes (bounded slot-fill) | ~$0.002 |
| Create workflow | 1 | yes (open) | ~$0.003 |
| Refine | 1 | yes (whole-doc) | ~$0.003 |
| Publish (incl. test) | 0 | no | $0 LLM |

At 1,000 messages/day: ~$1/day. The composer earns its cost only on genuinely hard cases.

---

## 19. Designing for the accuracy floor

gpt-5-mini tops out ~90% on this suite; the residual ~10% is genuinely-hard multi-intent /
self-contradiction phrasing, not a prompt gap. Design for it explicitly:
- A graceful **"I didn't quite catch that — could you rephrase?"** path for the residual
  op=None-that-should-have-been-a-clarification cases.
- Lean on the **deterministic gate + persisted-operation model** for the state-dependent
  members of the tail — those are handled by code, not by hoping the model improves.
- Never design as if the interpreter is 100% correct.

---

## 20. Design principles (summary)

- **One interpretation.** Intent is resolved exactly once (Interpreter → typed plan).
  Nothing downstream re-interprets. The composer is bounded execution, not a second brain.
- **Two kinds of context, kept separate.** Intent context → only the interpreter. World
  context → pulled by reference. The composer never sees the conversation.
- **State is gated, never inferred.** Permissions, connection, duplicate, in-flight, and
  data-availability are deterministic verdicts the interpreter only relays.
- **The atomic plan is the unit.** One message → one plan → one validated, immutable
  version, all-or-nothing.
- **Never serialize structured data to prose.** `capability_ref`, `when`, `params`, refs
  flow as fields; the composer receives the typed plan, never a description to re-parse.
- **Pending state is persisted, not re-derived.** Control turns and clarification answers
  resolve a persisted operation record, never re-interpreted chat history.
- **Transformations are visible steps.** No hidden mapping behavior; the runtime executes
  finalized JSON only.
- **The machine catches wrong-but-valid.** Mandatory test-before-publish; guards at the
  layer that can actually catch each problem.
- **Clarification is the default for ambiguity.** The system asks rather than guesses; the
  answer resumes the same plan.

---

## 21. Case coverage

| # | Case | Handler | Interpretations | Ref impact (§12) | Notes |
|---|---|---|---|---|---|
| 1 | Create workflow | composer | 1 | — | domain reasoning; trigger-first |
| 2 | Create from template | deterministic | 1 | — | template resolution |
| 3 | Add step (self-contained) | deterministic build | 1 | A | interpreter supplies capability_ref + params |
| 3 | Add step (needs capability pick / wiring) | composer slot-fill | 1 | A | bounded to affected steps |
| 4 | Edit/update step (literal) | deterministic | 1 | — | literal change |
| 4a | Replace step (preserve slot) | deterministic + bounded | 1 | C+B | preserve ID/position; validate downstream |
| 4b | Compound edit (insert + rewire) | compiler + bounded | 1 | F | one atomic plan |
| 5 | Remove step (no deps) | deterministic | 1 | — | — |
| 5 | Remove step (deps) | deterministic + bounded | 1 | B | ask: rewire / cascade / cancel |
| 6 | Move / reorder | deterministic | 1 | E | ref check; block circular |
| 7 | Rename | deterministic | 1 | — | string change |
| 8 | **Add condition / branch** | **deterministic/bounded build** | **1** | A | interpreter emits `when`/`routes` as data — NOT a composer case |
| 9 | Connect steps / compound insert+remap | compiler + bounded | 1 | F | one atomic plan |
| 9a | Insert transform step | compiler + bounded | 1 | A | explicit transform.jsonata@v1 / AI step |
| 10 | Set schedule / edit inputs | deterministic | 1 | — | — |
| 11 | Remove workflow input | deterministic | 1 | D | block with affected step list |
| 12 | Refine (cross-cutting) | composer | 1 | F | whole-doc |
| 13 | Test | deterministic | 0 | — | dry run on sample data |
| 14 | Publish | deterministic | 0 | — | connection + test gate |
| 15 | Pause / activate | deterministic | 0 | — | state toggle |
| 16–18 | List / view / explain / discovery | query | 1 | — | read-only |
| 19–25 | Run operations | deterministic | 0 | — | state ops from persisted record |
| 26–31 | HITL / approvals / connect | deterministic | 0 | — | platform flow |
| 32–34 | Control turns | deterministic | 0 | — | from persisted record |
| 35–36 | Query / discovery | query | 1 | — | read-only |
| — | Answer a clarification | resolve pending plan | 1 | — | from persisted record, not history |
