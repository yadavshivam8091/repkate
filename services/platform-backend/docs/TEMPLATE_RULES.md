# Template Rules

The one rulebook for authoring workflow templates. Every rule here is forced by
something the engine actually does — each cites the code that forces it. When a
rule and a template disagree, the template is wrong; when a rule and the engine
disagree, this document is wrong and must be fixed first.

`docs/AUTHORING_TEMPLATES.md` stays the field-by-field reference (document
shape, ref grammar, metadata, validation commands). This document is the
*design* rule: what a step is, which steps may exist, and why.

---

## Part 1 — How a run actually executes

Read this once; every rule in Part 2 falls out of it.

### 1.1 The pipeline

```
workflow.v1  ──build_plan()──►  plan.v1  ──Temporal──►  RunWorkflowImpl (Java)
(authored,      (publish time,     (what the engine        (the interpreter)
 validated)      mapping/plan.py)    fetches per run)
```

There is **one** Java workflow implementation for every customer workflow ever
built — the differences are all data in the plan (`RunWorkflow.java`). The
engine walks `ops` **in array order**; `then`/`else` pointers were already
lowered into per-op conditionals at publish (`lowering.py`), so at run time a
false conditional simply **skips its op** — there is no branching to follow.

### 1.2 Who executes a step — and what it costs

`mapping/plan.py::_EXECUTOR_BY_PREFIX` routes by the capability ref's namespace:

| prefix | executor | where it runs | cost per step |
|---|---|---|---|
| `connector.*` | connector | HTTP call to the connector service | 1 Temporal activity + 1 network call |
| `transform.*` | connector | **same HTTP call** — `transform.jsonata.apply` is a registered capability in the connector service, not an engine built-in | 1 activity + 1 network call |
| `agent.*` | agent | HTTP call to the agent service (LLM) | 1 activity + 1 network call + LLM cost |
| `logic.condition.*` | logic | **in-process** in the engine | ~free |
| `logic.timer.wait` | timer | durable Temporal sleep | free (holds no worker) |
| `human.*` | human | gate; waits for a signal, times out after **7 days** (`GATE_TIMEOUT`) | free while waiting |
| `browser.*` | session.browser | detached session, resumes on signal | a live browser |

**A transform step is a network round trip.** It is exactly as expensive to
run as a connector call. This is the engine-side reason "glue" steps are not
free, on top of the product-side reason (every step is a card the user reads).

### 1.3 Determinism — why computed values must be step outputs

The interpreter must be deterministic: no clock, no randomness, no I/O in the
workflow method, so a Temporal **replay** after a worker restart takes exactly
the same path (`RunWorkflowImpl` class comment). Two consequences:

- **The binder computes nothing.** `TokenResolver.java`: "Tokens do path
  lookup and concatenation, nothing more. No functions, no arithmetic, no
  `$now()` — anything computed is a transform step." A `{{$.path}}` token can
  fetch and interpolate; it can never calculate.
- **Inside a step, the clock is safe.** A transform or agent runs as an
  activity; its result is recorded in Temporal history, and replay reads the
  recorded result instead of re-executing. `$millis()` inside a JSONata step
  does not break replay. (It may still be the wrong design — see rule R4.)

### 1.4 Run state and missing values

`RunState.java`: state is `inputs` plus one recorded output per completed op.
Paths root at `inputs` or `steps` only. **A missing path resolves to `null`,
not an error** — an unreached op has no output, and a conditional referencing
it must simply be false rather than blow up the run. (The publish-time
validator is stricter than the runtime: it fails refs the runtime would
silently null. Author to the validator.)

`strictTypes` defaults to `true` in every plan (`plan.py`): a type mismatch at
a provider **stops the run** rather than coercing.

### 1.5 Triggers — what actually seeds the trigger's output

The trigger's event is recorded under `steps.<trigger_id>.output` at run start
(`RunWorkflowImpl.run`), **if** the launching command carries `triggerRef` +
`triggerEvent`. Who carries what today:

| launch path | `triggerEvent` | so `steps.<trigger>.output.*` is |
|---|---|---|
| engine poll source (`RunLauncher.java`) | the polled record | **populated** — this is how message/email-triggered templates read their payload |
| backend manual run (`runs/executor/temporal.py`) | **not sent** | missing → resolves `null` |
| backend scheduled run (same executor) | **not sent** | missing → resolves `null` |

**A cron-triggered template must not reference its trigger's output.** The
fire time (`occurrence_at`) is durably stored by the scheduler
(`scheduler_service/domain.py`) but is not passed into the run command today.
Until the backend threads it through, "now" can only enter a run via a step
that reads the clock (safe per 1.3) — never via a trigger ref.

### 1.6 Failure handling — three strategies, and only three

The engine implements exactly `FAIL` (stop the run — default), `SKIP` (record
nothing, carry on), `HUMAN_TAKEOVER` (park and ask) — `OnFailure.java`.
Transient errors are retried by **Temporal's activity retry policy** before
`on_failure` is ever consulted; `on_failure` is the decision *after* retries
are exhausted or the error is permanent.

The vocabulary used to disagree in three places and it cost 344 steps: the
schema allowed `retry` and `notify`, the engine knew neither, and the compiler
quietly mapped both to `fail`. `skip` — the one that means "carry on without
this step" — could not be authored at all. Fixed 2026-08-22; the schema is now
the single source and `tests/unit/test_failure_strategy_agreement.py` reads all
three (including the Java enum) and fails if they part again.

`notify: true/false` is a separate boolean and always worked — it is what
actually tells somebody, on any strategy.

### 1.7 Duplicate protection — Temporal ids, not memory

A run's Temporal id is `run:{workflowId}:{dedupeKey}`; duplicate delivery from
a poll page, a webhook retry, or a repeated schedule fire is **rejected by
Temporal**, not guarded in code (`RunWorkflow.java`, `RunLauncher.java`).

What this does **not** give you: memory *across* runs. There is no state,
dedupe, or "already notified" capability anywhere in the catalogue. An hourly
schedule that alerts on a still-true condition alerts **every hour**. Design
for that (rule R8).

### 1.8 Other engine facts worth knowing

- Activity timeout: 5 minutes start-to-close (`RunWorkflowImpl`).
- A gate unanswered for 7 days resolves through the op's `on_failure`.
- Published outputs come from the document's `output` map (singular), resolved
  against final run state.
- Every step's output is reported and queryable after the run — a step is the
  unit of observability. What isn't a step leaves no trace.

---

## Part 2 — The rules

### R1. A step is a card is an activity — the three are the same thing

The canvas shows steps, the run timeline shows steps, billing counts steps,
and the engine executes steps. Never design a presentation that shows fewer
(or more) cards than the engine runs. If a template has too many cards, it has
too many steps — fix the steps.

### R2. The canonical shape

Almost every template is:

```
READ (1–2)  →  EVALUATE (0–2)  →  DECIDE (0–1)  →  ACT (1–2)
connector       jsonata / agent     condition        connector / gate
```

Four to six steps. A template that wants more than ~7 steps is usually hiding
one of the violations below; find it before adding the step.

The allowed step kinds, exhaustively:

| kind | capability | when it earns a card |
|---|---|---|
| read | `connector.*` / `browser.*` | fetching from a real system |
| calculate | `transform.jsonata.apply` | deterministic computation whose output **drives action** — see R3 |
| compose | `transform.report.compose` | the message itself, from counts, totals and named rows — see R3 |
| judge | `agent.*` | judgement: classify, score, read, draft, interpret — see R3 |
| decide | `logic.condition.evaluate` | a visible fork; runs in-process, costs nothing |
| approve | `human.gate.approve` | a person must say yes |
| act | `connector.*` | sending, writing, filing |
| wait | `logic.timer.wait` | a genuine pause |

### R3. Calculate vs compose vs agent — the accountability rule

Three tools, and the line between the middle two is the one this rule got wrong
once already (see the note at the end).

- **`transform.jsonata.apply` (Calculate)** when the output *drives action on
  named records*: who gets messaged, which invoices get disputed, what amounts
  get posted. Deterministic, repeatable, auditable — never an LLM's call. Its
  `result` is deliberately untyped, so it can be passed whole but never pathed
  into (Part 3 §6).
- **`transform.report.compose`** when the output is *the message itself, built
  out of counting, adding, sorting and naming rows*. "7 bills past 30 days,
  ₹10,63,050 in total, oldest first: …" is arithmetic and formatting, not
  judgement. Declares `summary` (string), `flagged_count` and `total_count`
  (numbers) — so a send step can read the message and a condition step can
  branch on the count, which an untyped `result` cannot support.
- **`agent.*`** when the output needs *judgement*: classify this message, score
  this customer against a policy, read this receipt, draft a reply in the
  owner's voice, say what the position **means**. Prose that could be assembled
  is not judgement.

**A figure a person acts on must be computed, never generated.** This is the
whole reason `compose` exists rather than routing every digest through an agent:
a model restating "₹10,63,050 across 7 bills" can restate it wrongly, and a
receivables total that is subtly wrong in a customer's inbox costs more trust
than the step ever saved. Counting is not a language problem.

Authoring notes for `compose`:

- The expression returns `{"summary": …, "flagged_count": …, "total_count": …}`.
- `$inr(1063050)` → `"10,63,050"` — registered by the connector, because
  JSONata's own `$formatNumber` corrupts Indian grouping at most magnitudes.
- Handle the empty and single-row cases in the expression; a digest that reads
  "1 bills are" is the tell that nobody ran it.
- Prove it before shipping it:
  `node scripts/try-expression.mjs <case.json>` in the connector service checks
  the declared shape and prints the message a customer would receive.

History, so the mistake is not repeated: this rule used to say "never JSONata
string-concatenation to write a sentence a person will read — that is an agent's
job". That pushed every count and rupee total through an LLM. On 2026-08-23 the
catalogue had 97 `agent.report.summarise` steps, of which **77 were pure
counting and listing** and 20 wanted real interpretation; the agent service
(scaffold only) was gating 89% of the catalogue on arithmetic. Prose assembly
is not the same problem as prose authorship.

### R4. No step whose subject is a date

"Work out today's date" is not work a user recognises; it is our engine
showing its plumbing. Relative windows belong on the **read step as a
parameter** (`last_days: 30`), and the read step's *name* carries the window
("Get last 30 days' shipments"). Where a capability still takes absolute
`from_date`/`to_date` and cannot take a window, prefer changing the capability
(ours have no runtime yet — the contract is free) over adding a date step.

A date step is legitimate only when the computation genuinely depends on a
workflow *input* (a financial-year string, a user-chosen horizon) — a handful
of cases in the whole catalogue.

Clock reads (`$millis()`) inside a Calculate or agent step are replay-safe
(1.3) and permitted; a cron template must NOT try to read the fire time off
its trigger (1.5) until the backend passes it through.

### R5. Step names — the app does the talking

- Connector step: **`App · what happens`** — "Shiprocket · Get last 30 days'
  shipments", "WhatsApp · Tell the lab manager". The provider is right there
  in `capabilityRef`; the name confirms what the icon shows.
- Calculate step: the business question, no app, no technique — "Work out what
  the courier overcharged". Never "JSONata", never the mechanism.
- Agent step: the judgement — "Work out which samples are late and why".
- Condition: the question, ending in `?` — "Anything late?".
- Template name is a NAME people say out loud ("GSTR-2B Purchase Reconciler"),
  never a sentence; the sentence lives in `metadata.json`'s `outcome`.
- No technique, library, or wire format anywhere a user can read — including
  configuration fields (cron is edited and displayed in words via
  `lib/schedule.ts`; never shown raw).

### R5b. A condition's operator is authored, never asked

`operator` on `logic.condition.evaluate` is a blocking check, not a setup
question. Two reasons, both learned the hard way:

- A missing required field is normally SOFT — it becomes a question the user
  answers at install. Nobody installing a template picks a comparison operator,
  and a condition step without one used to publish clean and then fail the run
  **permanently**: the engine throws `ConditionTypeException` on an unknown
  operator, and that class is in `setFailWorkflowExceptionTypes`.
- It also closes the boolean-tree trap. `condition.py` can parse
  `{"and": [...]}`, but `ConditionOps.evaluate` reads only `left`/`operator`/
  `right` and the shared vectors contain no tree case — the engine was never
  taught to walk one. A tree has no `operator`, so it is now refused at publish.

**One comparison per condition step.** Chain steps for AND/OR until condition
groups land (Part 3 §7).

The operand type is checked too: `_operand_target` narrows `left`/`right` from
the capability's declared any-type union to what the operator actually needs, so
`greater_than` against a string is a publish error rather than a run failure.
That is why the operator names stay plain (`greater_than`, not
`NUMBER_IS_GREATER_THAN`) — the type is enforced, so the prefix would only be
decoration.

### R6. Types that actually connect

- Workflow inputs and capability numerics are **`number`, never `integer`** —
  `integer` is not in `logic.condition.evaluate`'s operand union and not a
  workflow input type, so an `integer` field is a dead end.
- A capability output a template must branch on or traverse must be
  **declared** in `output_schema` (`properties`, `items.properties`). Prose in
  a `description` is invisible to the validator; an opaque `result` can be
  passed whole but never pathed into. When authoring a new capability, declare
  the fields you know templates will read.
- `strictTypes` is on: do not rely on coercion.

### R7. Failure policy — author what the engine runs

Three strategies, and the choice is decided by **what runs after this step**:

- **`skip`** — something downstream still needs to run, and nothing downstream
  reads this step's output. A bulk send that partly fails must not stop the
  summary and the escalation that follow it. This is the case that was broken:
  58 steps meant "carry on" and were stopping the run, so the failure of a
  notification suppressed the report about that failure.
- **`fail`** (default) — this step is the last thing, or something downstream
  reads its output. Both matter: a green run when the message never went tells
  the owner their customers were contacted when they were not, and skipping a
  step whose result is read hands the reader nothing. If posting receipts to
  Tally fails, do not go on to report what posted.
- **`human_takeover`** — a person can unstick it.

Never author `retry`: Temporal retries transient errors before `on_failure` is
consulted at all, so it is redundant by the time this is read. Set
`notify: true` alongside any strategy to tell somebody.

### R8. Design for repeat fires — there is no memory between runs

No capability remembers what a previous run sent (1.7). Therefore:

- An hourly/daily watch alerting a **team** is fine — an ops digest repeating
  while the condition persists is a feature.
- A schedule messaging **customers/patients per record** is NOT fine — they
  get the same message every fire. Until a state capability exists, per-record
  outbound to external people must be driven by an event (poll trigger on the
  record) or gated by a human, not by a bare cron.

### R9. One template, one audience, one outcome

A template that reads once and tells two different people two different things
is two templates sharing a read. Split it unless the second notification is a
one-line escalation of the first. (Measured: splitting costs ~0.3 steps per
audience and halves the setup questions per install.)

### R10. Inputs are setup burden

Every input is a question at install time. Before adding one, check: can the
value ride an existing input (interpolated into an agent's `focus`), default
sensibly, or come from the connected account? Under 5 inputs is good; more
than 7 means the template is doing the user's job instead of reducing it.

---

## Part 3 — Gaps this rulebook is waiting on

Tracked so a rule can tighten when its gap closes:

1. **Backend does not seed `triggerEvent` for scheduled/manual runs**
   (`runs/executor/temporal.py` builds the RunCommand without it; the engine
   already supports it generically). Closing this unlocks
   `{{$.steps.<trigger>.output.fired_at}}` and deletes R4's clock-read
   exception.
2. **`FailureStrategy` schema mismatch** (1.6). Fix = schema
   `fail | skip | human_takeover` + migration of authored `retry`/`notify`.
3. **No state/"already sent" capability** — R8 exists because of this.
7. **No condition groups.** `condition.py` has `CondAnd`/`CondOr`/`CondNot` and
   `evaluate_condition` walks them, vector-tested — but the Java side does not,
   so a tree is refused at publish (R5b). Finishing it means the Java walk plus
   `plan-v1-vectors` cases; the win is one card for "amount > 1000 AND not
   blacklisted" instead of three chained condition steps.
8. **Document format migrations are wired but empty.**
   `definition/document.py` holds the loader and an empty `MIGRATIONS` list.
   The read paths that matter already route through it, so the first format
   change is one function and one tuple. Note `schemaVersion` versions the
   CONTRACT; `workflow_version.version` (integer, per edit) and
   `WorkflowJson.version` (semver, display only) version the CONTENT.
4. **`agent.report.summarise` does not exist yet** — the general
   list-in/summary-out agent that R3 routes the 62 sentence-writing
   transforms to. Needs: `rows`/`as_of`/`audience`/`focus`/`max_length` in,
   `summary` + declared `number` counts out.
5. **Read capabilities take absolute dates** — `last_days` (or equivalent
   window param) needed on our own read actions so R4 can hold everywhere.
6. **`transform.jsonata.apply.result` is untyped** — deliberate (assignability),
   but it means a Calculate output can be passed whole, never traversed;
   plan multi-value needs as separate steps or an agent with declared outputs.

---

## Part 4 — Worked example: Lab TAT Breach Watch

Before (shipped today): 9 steps — two date transforms, read, filter transform,
condition, reshape transform, patient bulk-send, sentence transform, manager
send. Violates R4 (two date cards), R3 (sentence by concatenation), R8
(hourly cron messaging patients per record), R9 (two audiences).

After, per the rules — 4 steps, manager only:

```
1. Crelio · Get the last 2 days' samples        connector  (last_days: 2)
2. Work out which samples are late and why      agent      (reads raw samples; counts + summary out)
3. Anything late?                               condition  (breached_count > 0; in-process)
4. WhatsApp · Tell the lab manager              connector  (summary → template field)
```

The patient-notification half becomes its own template (R9) and waits on the
state capability (R8) before it can ship on a cron.
