# Chat v1 → operations: the plan

Decided 2026-08-07. Supersedes the v2-replaces-v1 direction: **v1 stays, and gets
v2's proven mechanics.** v2's engine is not deleted, but nothing new is built on it.

## The one change everything else follows from

The authoring agent stops emitting a **document** and starts emitting
**operations**.

```
today    model → WorkflowJson → guards+catalog → violation → ModelRetry → model → …
                                                              ⚠ retrying a WHOLE
                                                                DOCUMENT: one bad ref
                                                                among 19 steps
                                                                regenerates all 19.
                                                                Observed 40+ calls
                                                                for one rename.

after    model → Operation[]  → apply to candidate → validate
                                 ⚠ a malformed document stops being something we
                                   CATCH and becomes something that cannot be
                                   EXPRESSED
```

**ModelRetry is kept.** What changes is its granularity: retrying 3 operations
with a specific error ("operation 2: step s3 has no output field 'summary'") is
cheap and precise, where retrying a whole document is neither. Self-correction is
the agent's job — it is the only layer that CAN fix a wrong reference, because
fixing it requires knowing what the user meant.

## Three kinds of problem, three owners

The load-bearing split:

| problem | example | owner | mechanism |
|---|---|---|---|
| model got a fact wrong | `unknown_output_path`, `unknown_capability`, `type_mismatch` | **the model** | `ModelRetry` |
| user hasn't told us | `required_missing` on `channel` | **the user** | card |
| something slipped through | retries exhausted; a non-chat client | endpoint | `problems[]`, last resort |

`required_missing` must **never** trigger `ModelRetry` — that is asking the model
to invent a Slack channel. A bad ref must **never** become a card — that is asking
the user to debug the model's wiring.

Everything below is either a consequence of that, or a gap it exposes.

---

## Layer responsibilities

The point of the whole redesign: know exactly which layer owns what.

```
╔═ AGENT LAYER ═══════════════════════════════════ ▓ LLM ══╗
║  ROUTER      classify into one leg — narrows, produces    ║
║              nothing else                                  ║
║                                                            ║
║  AUTHORING   1. pick capabilities        (find_capabilities)║
║              2. carry values it has                        ║
║                 + draft content → mark in `suggested`      ║
║              3. wire references between steps              ║
║              4. self-correct on a hard validation error    ║
║                                                            ║
║  ✗ never emits a document   ✗ never invents a destination  ║
║  ✗ never writes questions   ✗ never applies or saves       ║
╚════════════════════════════════════════════════════════════╝
                            │ Operation[]
                            ▼
╔═ VALIDATION LAYER ══════════════════════════════ ░ code ══╗
║  apply to candidate (in memory) → validate                 ║
║  hard error       → back to the agent   (ModelRetry)       ║
║  required_missing → forward to the user (card)             ║
║  clean            → forward to persistence                 ║
║  ✗ never persists — a retry must never race a write        ║
╚════════════════════════════════════════════════════════════╝
                            ▼
╔═ PERSISTENCE LAYER ═════════════════════════════ ░ code ══╗
║  apply for real → save one version → STATE_SNAPSHOT        ║
║  `problems[]` = safety net, normally empty                 ║
╚════════════════════════════════════════════════════════════╝
```

Job 4 is why `ModelRetry` survives: the agent is the only layer that CAN fix a
wrong reference, because fixing it requires knowing what the user meant.

## Target flow

```
message
   │
   ▼
⓪ TRANSPORT                                              ░ code
   RunAgentInput.resume[] present + plan pending?
     → fold answers into the SERVER's plan copy
     → complete? apply+save : re-derive cards          0 MODEL CALLS
   else → mark pending plan SUPERSEDED, continue
   │
   ▼
① ROUTER                                          ▓ cheap model
   out: authoring | execution | information | general
   ✗ no document  ✗ no catalog  ✗ changes[]  ✗ clarifications[]  ✗ ready
   │
   ├─ execution   → card, 0 calls        (unchanged)
   ├─ information → read tools           (unchanged)
   ├─ general     → reply rides in router output, 0 calls  (unchanged)
   │
   ▼ authoring
② AUTHORING AGENT                                 ▓ main model
   output_type = list[Operation] | Answer
   tool: find_capabilities                (read-only — no apply, no save)
   FOUR jobs: pick capabilities · carry/draft values · wire refs ·
              SELF-CORRECT on a hard validation error
   │
   ▼ @output_validator
③ apply to candidate + validate                          ░ code
   apply_operations(doc, ops)   ← in MEMORY, not saved
   validate(candidate) → MappingError[]
   │
   ├─ hard error (unknown_output_path / unknown_capability / type_mismatch)
   │     → raise ModelRetry("operation 2: …")  ──► back to ②, SMALL payload
   │
   └─ required_missing only → continue (that is the USER's to answer)
   │
   ▼
④ derive_cards                                            ░ code
   validator `required_missing`  → empty required fields
   operation `suggested[]`       → prefilled editable fields
   │
   cards? → persist plan on session → emit card → END TURN   (nothing saved)
   │ none
   ▼
⑤ run_workflow_operations(dry_run=False)                 ░ code
   apply → validate → SAVE → STATE_SNAPSHOT
   problems[] here = safety net; normally empty because ③ already caught it
```

**Nothing partial is ever written.** Applying to a candidate is in-memory;
saving is a separate step that only happens with a complete plan.

---

## Already built (2026-08-07, this session)

| file | what |
|---|---|
| `workflow_service/authoring/operations.py` | 8 typed ops + discriminated `Operation` union |
| `workflow_service/authoring/apply.py` | `apply_operations`, `OperationsFailed(index, op, error)` |
| `workflow_service/authoring/deterministic.py` | + `replace_step_capability`, `remove_step_param`, `add_trigger`; `append_step` gained `before=` |
| `workflow_service/definition/schemas/operations.py` | request/response envelope |
| `workflow_service/definition/operations_service.py` | resolve doc → identity → apply → validate → save |
| `POST /workflows/operations` | live, verified against the real catalog + DB |
| `GET /capabilities/{ref}` | capability detail with full `input_schema` + `output_schema` |
| FE `lib/api/workflow-operations.ts` | typed client |
| FE `template-setup-dialog.tsx` + `use-start-workflow.ts` | template popup, no chat turn |

---

## Phase 0 — fix what's already built

Small, and Phase 2 depends on the first item.

**0.1 · `MissingField` → `ClarificationItem`**
`definition/schemas/operations.py` invented a thin `{step_id, field, message}`.
It cannot express the two card kinds (empty-required vs prefilled-editable).
`ClarificationItem` already has `default`, `options`, `input_type`, `required`,
`section`, `resolve_at`. Use it.

**0.2 · Conflict token → `content_sha256`**
`base_version_id` compares `draft_version_id`, which **never changes across
edits** — `_save_draft`: *"the draft is MUTABLE (max one per workflow). Edits
update the single draft row in place."* So the check is a no-op in exactly the
case it exists for: two tabs both read the same id, both pass, second write wins
silently. Switch to the content hash (already computed for dedup); expose it on
`get_workflow`.

---

## Phase 1 — the authoring flip *(the core change)*

`chat_engine/agents/workflow_authoring_agent.py`

| | from | to |
|---|---|---|
| `output_type` | `WorkflowJson` | `list[Operation] \| Answer` |
| `@agent.output_validator` | validate + **persist**, retry on any violation | apply-to-candidate + validate; `ModelRetry` on **hard errors only**; never persists |
| `_MAX_RETRIES = 2` | | **kept** — the payload being retried is now 3 operations, not a 19-step document |
| prompt | "here is the document, return a new one" | "name the operations" |

The validator no longer persists. Its job is: apply to a candidate, validate, and
either hand a hard error back to the model or hand a clean plan forward. Saving
moves out to the persistence layer, so a retry never races a write.

`Answer` is a valid output so *"what should I build?"* returns a suggestion
instead of being forced into a plan.

`chat_engine/agents/orchestrator.py` — calls `run_workflow_operations()`
in-process rather than `validate_and_persist`. **Same function the HTTP endpoint
calls; no self-HTTP hop.**

`try_dispatch` stays but widens: the router's typed changes are already
near-operations, so unambiguous ones (rename, set_input, schedule, remove) map
straight to `Operation[]` with **zero model calls**.

---

## Phase 2 — clarification derived, not written

New: `chat_engine/cards.py` (port of v2's `cards_for_plan`, re-pointed at
`Operation[]`).

**Two sources merge into one card list:**

| card | source | e.g. gmail→slack |
|---|---|---|
| empty + required | validator `required_missing` | `channel` — never assumed |
| prefilled + editable | operation `suggested[]` | `text` = "New email: {{…subject}}" |

The validator only reports **absent** fields (`validator.py:441
check_required_covered`). A model-drafted value *is* mapped, so the validator is
correctly silent — "who supplied this" is a property of the operation, not the
document. Hence `suggested[]`.

Enrichment reads the same `input_schema` the validator loaded:

| `ClarificationItem` field | filled by |
|---|---|
| `key` | code — `{op_id}.{field}` |
| `question` | code — the schema's own `description` |
| `options` | code — schema `enum` |
| `input_type` | code — `enum ? dropdown : text_input` |
| `required` | code — schema `required` |
| `section` | code — step name |
| **`default`** | **model** — its `suggested` value |

Add `suggested: list[str]` to `AddStepOperation`.

**Prompt rule:** draft content you were asked to write (message body, subject)
and name it in `suggested`. **Never draft a channel, address, recipient, account
or id** — wrong wording is visible before it's used; a wrong destination is only
visible after something has been sent.

---

## Phase 3 — transport: the resume path

**3.1 · Read `RunAgentInput.resume[]`.** Already on the object
(`{interrupt_id, status: resolved|cancelled, payload}`), currently ignored —
`api/router.py:45` reads only the latest *text* message. Today's answers arrive
as prose and get re-parsed; `resume[]` gives structured payload, a stale-card
check via `interrupt_id`, and cancel as protocol instead of a yes/no word list.

**3.2 · Persist the pending plan** on the session row when a card is emitted.

**3.3 · Fold answers in code.** Machine-made keys → dict lookup, no
interpretation, **0 model calls**. This is what makes the loop provably
terminate.

**3.4 · Supersede on non-answer.** Free text while a card is pending →
pending plan discarded (never half-applied), card goes **inert not hidden**,
message routes normally. The superseded plan is handed to the authoring leg as
context so a prose answer ("the channel is #ops") completes it rather than
replanning blind. Discard rather than park: the document can move underneath a
parked plan.

**Approve/answers go through the chat session, not direct to
`/workflows/operations`** — the plan is server state; a client sending it back
puts authoritative state where it can go stale or be tampered with. The visual
builder posting operations directly is fine precisely because it has no
server-side plan to contradict.

---

## Phase 4 — strip the router

`chat_engine/agents/intent_agent.py` — remove from the schema and prompt:
`changes[]`, `clarifications[]`, `ready`, the workflow-document instruction
block, the capability tools, step-ref resolution.

Keeps: the 4-way discriminated union, and three facts as dynamic instructions
(draft bound? plan pending? which surface?).

**Kills the double read** — today the router *and* the composer each load the
document and the catalog. After this, only the authoring leg does.

**Accept knowingly:** with `ready` gone the router can no longer end a turn, so a
vague authoring message costs two calls instead of one. That's the price of
removing the overlap.

Candidate for a cheaper model tier.

---

## Phase 5 — dynamic instructions

`instructions` (unlike `system_prompt`) are **not carried into message history**,
so state is injected fresh each run instead of five stale document snapshots
accumulating across five turns.

```python
@authoring.instructions
def document(ctx) -> str: ...          # current steps, or "blank page"

@authoring.instructions
def template_state(ctx) -> str:        # returns "" unless Mode.TEMPLATE
    ...                                # → template rules never load elsewhere

@authoring.instructions
def superseded(ctx) -> str: ...        # the abandoned plan, for prose answers

@authoring.instructions
def facts(ctx) -> str: ...             # timezone — never ask for it
```

Also: `deps_type=StateDeps[WorkflowSnapshot]` separates *state* from *services*
(today `AgentContext` mixes both), and `replace(deps)` per request — the recipe
example flags this explicitly: *"dispatch_request mutates deps.state from the
request, so give each request its own copy."*

---

## Phase 6 — streaming state

Emit `STATE_DELTA` **from the apply loop** (code), not from a model tool:

```python
for index, operation in enumerate(operations):
    document = _apply_one(document, operation)
    stream.emit(StateDeltaEvent(...))          # canvas builds up live
```

The AG-UI generative-UI example does this from a tool the model must remember to
call; ours is executor-driven, so it **cannot be forgotten**.

Deletes three documented FE workarounds, each commented `// v1 streams no
workflow document (no STATE_SNAPSHOT)` — including one noting that a rename left
the canvas showing a stale document *"with no way to notice."*

FE `lib/sdk/stream/reducer.ts` + `json-patch.ts` exist but are **imported
nowhere** — scaffolding waiting for exactly this.

---

## Phase 7 — FE

- send `resume[]` instead of a composed answer string
- render `ClarificationItem.default` as an editable prefill, `options` as a
  dropdown, `section` as a per-step group
- inert (not hidden) card on supersede
- consume `STATE_SNAPSHOT`/`STATE_DELTA`; delete the turn-end refetches

---

## Deliberately later

| | why |
|---|---|
| **assistant agent** (Slack/Teams/WhatsApp) | different shape — a bounded **tool loop**, not a pipeline. Legs masked by surface: no `authoring` off-web. Asked to build → creates a draft stub and replies with a builder link |
| **video → workflow** | an **adapter** producing the same `Operation[]`, not a third agent |
| **`ui_schema`** (dynamic options, `hidden_when`, field order) | real gap — Slack's `channel` asking for a raw ID is the worst UX we have — but speculative until a form exists to prove what hurts |
| **session first message** seeded from readiness | handled by cards for now |
| **idempotency store** (`client_request_id`) | accepted risk: a retried create can double-create |

## Not adopted, and why

- **Whole-document tools** (`display_recipe(recipe: Recipe)`) — safe for a
  5-field Recipe with no internal references, fatal for `workflow.v1` with stable
  ids and cross-step refs. That IS v1's current bug.
- **Sub-agents to shrink prompts** — trades prompt size for a prose handoff, the
  exact bug class being removed. Techniques in Phase 5 shrink it without a seam.
- **LLM routing with confidence scores** — mode/leg comes from facts, not a guess.
- **Merging `general` into `information`** — would cost the free 0-call chit-chat path.

## Order

```
0 ──► 1 ──► 2 ──► 3        1 alone kills the 40-call loop
      │                     2 is the prompt's biggest deletion
      └──► 4 ──► 5          3 is what makes multi-turn safe
                 6 ──► 7    4+5 shrink the prompt
```
