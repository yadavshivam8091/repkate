# Workflow Trigger Model

How a workflow starts running, what data the trigger provides, and how that data flows
into conditions and actions.

---

## Trigger → Condition → Action model

```
TRIGGER          →  CONDITION (optional)      →  ACTION
(how it starts)     (logic.condition.evaluate)    (what to do)
     │                      │                          │
     │  provides data       │  checks trigger          │  runs when
     │  (inputs, message)   │  or step output data     │  condition passes
     ▼                      ▼                          ▼
scheduler            is_unpaid (check status)     send_slack (notify)
```

The trigger is the first data source. It's followed by zero or more steps, the first of
which may be a condition (`logic.condition.evaluate`) that gates subsequent actions with
`when: {ref: "steps.<condition_id>.output.passed", equals: true}`.

Example (from Razorpay template):

```
Step 1: check_status  →  Step 2: is_unpaid (condition)  →  Step 3: send_nudge (action, when=is_unpaid.passed)
```

---

## Current trigger: scheduler

**Source of truth:** `WorkflowJson.scheduler: WorkflowScheduler | None`

| State | Meaning | Data available |
|---|---|---|
| `scheduler = None` | Manual / on-demand run | `inputs.*` only (user provides) |
| `scheduler = {cron, tz, inputs}` | Scheduled recurring run | `inputs.*` from scheduler defaults + input_json |

No message, webhook, or agent trigger data exists today. Any `when` condition that tests
trigger data (e.g. "if the incoming message says X") has no data source on a scheduled
workflow — the preflight must block this and ask the user to switch triggers.

**How schedule is set:**

```json
{
  "scheduler": {
    "cron_expression": "0 10 8 * *",
    "timezone": "Asia/Kolkata",
    "input_json": {"notify_whatsapp": "+9198..."}
  }
}
```

`set_schedule` tool → deterministic mutator → `WorkflowEditIntent(operation="update_schedule")`.

---

## Future triggers

When a new trigger type is added, it gets its own sub-field on `WorkflowJson` — NOT a
catch-all `trigger.type` enum. Each trigger declares its shape independently, avoiding
incomplete-union problems (half the variants unimplemented, model forced to guess).

| Trigger | Field | Status | Data produced |
|---|---|---|---|
| Schedule | `scheduler` | Live | `inputs.*` (cron fires, picks up defaults) |
| Manual | `scheduler = None` | Live | `inputs.*` (user fills on run) |
| Message / chat | `message_trigger` | Not built | `trigger.message` (text of incoming message) |
| Webhook | `webhook_trigger` | Not built | `trigger.body` (incoming HTTP payload) |
| Proactive agent | `agent_trigger` | Not built | `trigger.intent` (agent-delegated task data) |
| API call | `api_trigger` | Not built | `trigger.params` (caller-supplied payload) |

Each future trigger field follows the same pattern: declare its shape independently,
document its data contract, and let the preflight check validate `when` references
against the trigger's actual data.

---

## Decoupling triggers from activation (DESIGN — not built)

Declaring a trigger field is only half of it. Something has to **activate** it at
deploy and **deactivate** it on pause/delete/redeploy. Today that half is welded to
cron in three places:

| Coupling | Where | Why it blocks a second trigger |
|---|---|---|
| The deploy graph asserts a scheduler exists | `orchestration/graph/nodes.py:161` — `assert state.workflow_json.scheduler is not None` | a webhook-triggered workflow has no `scheduler`; this node cannot run for it |
| The port speaks cron | `orchestration/ports.py:75` — `SchedulerPort.create_schedule(cron_expression, timezone, input_json)` | a webhook has no cron and no timezone |
| One node per trigger | `ScheduleNode` reads `workflow_json.scheduler` directly | each new trigger means another bespoke node + another bespoke port |

Adding triggers on top of that shape leads to exactly the failure the section above
warns about: either N near-duplicate nodes, or one port widened with optional fields
until nothing is required and every caller guesses.

### The activation registry

Keep per-trigger fields on `WorkflowJson` (unchanged — that decision stands). Add one
indirection so the graph stops knowing trigger types:

```
WorkflowJson
  scheduler        ─┐
  message_trigger  ─┤   declared triggers (data)
  webhook_trigger  ─┘
                    │
                    ▼
        TRIGGER_ACTIVATORS: {field_name -> TriggerActivator}
                    │
   ActivateTriggersNode: for each DECLARED field, call its activator
                    │
   ┌────────────────┼─────────────────┬──────────────────┐
   ▼                ▼                 ▼                  ▼
SchedulerActivator  MessageActivator  WebhookActivator   (next one)
   │                ▼                 ▼
   ▼            chat binding     ingress registry
scheduler_service
```

```python
class TriggerActivator(Protocol):
    """Owns one trigger type's lifecycle. Registered by field name."""

    field: str          # the WorkflowJson field this activates, e.g. "scheduler"
    produces: tuple[str, ...]   # trigger.* paths it makes available (for preflight #5)

    async def activate(self, *, account_id: str, workflow_id: str,
                       trigger: Any, workflow_json: WorkflowJson) -> None: ...

    async def deactivate(self, *, account_id: str, workflow_id: str) -> None: ...
```

What this buys:

- **Adding a trigger touches no existing node.** New field + new activator + one
  registry entry. `ActivateTriggersNode` iterates whatever is declared; it never
  learns a type name.
- **Each trigger keeps its own backing service.** Cron → `scheduler_service`;
  webhook → an ingress registry; message → a chat binding. The graph does not know
  which, and `SchedulerPort` stays cron-shaped instead of becoming a union of
  everything.
- **Symmetric teardown.** `deactivate` per activator replaces today's
  `cancel_schedules_for_workflow` call sites, so pause/delete/redeploy clean up every
  trigger, not just cron. (Today a non-cron trigger would silently survive a pause.)
- **`produces` feeds preflight #5 directly.** The check "does anything produce the
  data this `when` tests?" becomes: union `produces` across declared activators and
  test membership. Generic, no per-trigger branching in the validator.

### Multiple triggers at once

The registry makes "scheduled **and** webhook-triggered" fall out for free, which the
single-`scheduler` shape cannot express. Worth deciding deliberately rather than by
accident: allowing it means `trigger.*` data availability becomes
per-execution-path, not per-workflow — a `when` on `trigger.body` is satisfiable on a
webhook run and not on the 9am cron run of the same workflow. **Recommendation:
allow the schema to hold several, but keep V1 to one declared trigger** and have
preflight reject multiples until path-sensitive lineage exists. The alternative is a
condition that is valid on some runs and dangling on others, which is the K3 bug with
extra steps.

### Polling is not a trigger — it is a schedule plus state

Polling ("watch for new rows / new emails and act on what changed") looks like a
trigger but is structurally different from every row in the table above. Those are all
*wake-up* signals: something external happens, the workflow runs, the trigger data is
the event. Polling has no event — it re-checks on a timer and must know **what it
already saw**.

That means it needs something no current trigger has: durable per-workflow cursor
state that survives between runs, is read at run start, and is written back at run
end.

```
polling_trigger: {
  cron_expression / interval   # reuses the scheduler machinery to fire
  source                       # what to poll (capability ref + params)
  cursor_field                 # what makes an item "new" (e.g. updated_at, id)
  cursor_state                 # NOT in workflow_json — see below
}
produces: trigger.new_items    # only the items since the last cursor
```

The design decision to make explicitly: **`cursor_state` must not live in
`workflow_json`.** That document is the versioned, immutable-per-deploy definition;
a cursor is fast-moving runtime state. Putting it there would mint a new workflow
version on every poll and make "the definition changed" meaningless. It belongs
beside run state, keyed by `(workflow_id, trigger_field)`.

So polling composes: activated *through* `SchedulerActivator`'s machinery (it is
cron-fired), but with its own activator that also provisions cursor storage, and its
own `produces` contract. That is only expressible cleanly **because** activation is a
registry rather than a hard-coded node — a good sign the abstraction is the right one.

### Sequencing

1. `TriggerActivator` protocol + registry; port `ScheduleNode` to
   `ActivateTriggersNode` with `SchedulerActivator` as the only entry. **No behaviour
   change, fully covered by existing deploy tests** — this is the refactor that makes
   the rest additive.
2. Symmetric `deactivate` across pause/delete/redeploy paths.
3. Preflight #5 driven by `produces` (the K3 fix). **Do this before any new trigger** —
   it is the guard that makes a new trigger's data contract enforceable rather than
   decorative.
4. First real second trigger (`message_trigger`) to prove the pattern end to end.
5. `polling_trigger` + cursor storage, last, because it needs (1)-(4) plus new state.

---

## Condition model (`when`)

A step's `when` is a `map.v1` boolean tree (`JsonObject`):

```json
// Simple reference to a condition step's output
"when": {"ref": "steps.is_unpaid.output.passed", "equals": true}

// Compound: AND, OR, NOT
"when": {
  "all": [
    {"ref": "steps.check.output.valid", "equals": true},
    {"ref": "inputs.require_notify", "equals": "yes"}
  ]
}
```

**Rule:** `when.ref` MUST point to an existing step that is a `logic.condition.evaluate`
capability — or, in the future, a trigger data field. A `when` that references a
non-existent step or a non-condition step is invalid.

---

## How the model produces this (LLM path)

When the chat agent interprets a conditional intent:

1. Model sees: "only send Slack if the deal is high-value"
2. Model emits **two** steps via `add_step`:
   - Step 1: `logic.condition.evaluate` ("deal_value > threshold")
   - Step 2: `connector.slack.send_message` with `when: {ref: step_1.output.passed}`
3. `_is_conditional_description` guard: if description has conditional keywords but NO
   `when` on the emitted step, reject before composer runs
4. Composer's `propose_step.md` already instructs: conditional intent → must produce a
   condition step + gated action

---

## Preflight #5 (data-availability)

Before a conditional step is saved, validate that every `when` reference resolves:

1. Walk the `when` tree, extract all `ref` values
2. For `steps.<id>.output.*` → verify step `<id>` exists in the workflow
3. For `inputs.<name>` → verify input `<name>` is declared
4. For `trigger.*` → verify the workflow has a trigger that produces that data
   (schedule-only today → no trigger data → block)

Returns a `ClarificationRequest` (not an error) when any reference is unresolvable.

Implementation: `_missing_data_source()` in `llm_composer.py`, right after the existing
conditional-unconditional backstop. ~20 lines.

---

## Future: LLM-augmented conditions

Today's `logic.condition.evaluate` is deterministic (`equals`, `greater_than_or_equal`,
`contains`, etc.).
Later, a condition step can reference a lightweight LLM call that interprets the trigger
data ("is the email high priority?") and returns a boolean. The structure doesn't
change: still a step with `capabilityRef`, still referenced by `when.ref`. Only the
condition step's implementation changes.

---

## Guard summary

| Layer | What | Where |
|---|---|---|
| Chat agent | Forces model to emit condition step + `when` as data | `add_step.md` prompt, `_is_conditional_description` guard |
| Composer | Conditional intent without conditional step → clarification | `llm_composer.py` backstop (already shipped) |
| Preflight #5 | `when.ref` points to non-existent/non-condition step → clarification | `llm_composer.py` (to build) |
| Duplicate (#1) | Adjacent step same purpose → confirmation | `llm_composer.py` + handler (built) |
