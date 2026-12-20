# Authoring a workflow template

A template is a **`workflow.v1` document with declared `inputs[]`** plus a row of
presentation metadata. The document is what runs; the metadata is how the
gallery shows it. They live in separate files on purpose — `WorkflowJson` sets
`extra="forbid"`, so a `description` key inside the document makes it invalid.

```
<template-dir>/
  tmpl_<snake_name>.json     the workflow.v1 document   (one per template)
  metadata.json              presentation for ALL of them, keyed by file stem
```

Seeded by `scripts/seed_templates.py`, which validates against the real
`WorkflowJson` model **and** diffs every `capabilityRef` against the live
catalog before writing anything.

```bash
uv run python scripts/seed_templates.py --dir <path> --dry-run   # validate only
uv run python scripts/seed_templates.py --dir <path>             # upsert
uv run python scripts/seed_templates.py --dir <path> --prune     # + delete curated rows not in <dir>
```

> `docs/repkate_templates.md` (6.8k lines of JSON in markdown fences) is the
> **legacy** format. The fence-parsing reader was deleted because transcription
> could silently disagree with the workflow it claimed to describe. Templates are
> read from disk now. Don't add to that file.

---

## 1. The document

```json
{
  "schemaVersion": "workflow.v1",
  "workflowId": "tmpl_auto_invoice_collector",
  "version": "1.0.0",
  "name": "Auto Invoice Generator & Payment Collector",
  "inputs":   [ … ],
  "triggers": [ … ],
  "steps":    [ … ],
  "output":   { … }
}
```

`workflowId` must equal the filename stem. `version` must be **semver** — `"1"`
is a known defect across the existing set. Everything is camelCase on the wire
(`schemaVersion`, `workflowId`, `capabilityRef`), snake_case in Python.

### `inputs[]` — the setup blanks

These become the template's setup card: the questions a user answers once,
before anything runs.

```json
{ "name": "accounting_software", "type": "string", "required": true,
  "label": "Accounting Software", "description": "tally or profitbooks" }
```

`type` ∈ `string · number · boolean · date · datetime · file · json`.
Reference them anywhere with `{{$.inputs.<name>}}`.

### `steps[]`

```json
{
  "id": "step_create_invoice",
  "capabilityRef": "connector.profitbooks.create_invoice",
  "name": "Create Invoice",
  "purpose": "Generate invoice with line items, GST, customer details",
  "input": { "customer": "{{$.inputs.customer_name}}" },
  "on_failure": { "strategy": "fail", "notify": false }
}
```

| Field | Notes |
|---|---|
| `id` | unique, ≤120, referenced by `{{$.steps.<id>.…}}` and by `next`/`then`/`else` |
| `capabilityRef` | `category.provider.action` — must exist in the catalog |
| `name` / `purpose` | card label / why this step exists |
| `input` | map.v1 params — see §2 |
| `output` | **never author this**; stamped from the catalog at save time |
| `credential_ref`, `required_refs` | which connection this needs |
| `when` | map.v1 boolean guard: `{ref,equals}`, `{all:[…]}`, `{any:[…]}`, `{not:{…}}` |
| `next` / `then` / `else` | flow pointers — a step continues **or** branches, never both. `then`/`else` only on `logic.condition.*` |
| `on_failure` | `{strategy: fail\|retry\|human_takeover\|notify, notify: bool}` |

Omitting all pointers means array order runs. That works, but branching is only
possible with `then`/`else`.

### `triggers[]`

Same shape as a step — `{id, capabilityRef, input}`. Empty means run-on-demand
only.

```json
"triggers": [
  { "id": "new_email", "capabilityRef": "connector.gmail.gmail_new_email_received", "input": {} }
]
```

**A trigger's payload is referenceable** as
`{{$.steps.<trigger_id>.output.<field>}}` — exactly like a step's output. Never
add a search/list/get step after an event trigger just to re-fetch what it
already delivered; the redundant node is a defect, not a workaround.

Schedules are the exception: `logic.schedule.cron` delivers *no data*, so a
scheduled template genuinely does need a reading step.

With **several** triggers only the fired one carries data on a given run, so
wrap the alternatives in `$coalesce` — a bare reference to one of them is
rejected as `trigger_ref_ambiguous`.

### `output` — do not skip this

A workflow with no declared outputs returns an empty `outputs_json`. It runs,
does the work, and surfaces **nothing** to the UI or the caller. All 52 existing
templates have this defect. For a gallery template it is fatal.

---

## 2. map.v1 references — the single biggest trap

**The engine resolves only `{{$.path}}` string tokens.** `build_plan()` passes
`input` through verbatim.

```json
"input": { "data": "{{$.steps.s1.output.result}}" }     ✅
"input": { "data": { "$ref": "steps.s1.output" } }      ❌ reaches the connector as a literal dict
```

The `$ref` object form is **not rewritten anywhere**. A step written that way
silently receives `{"$ref": "steps.s1.output"}` as its value. 262 of 291
references in the existing template set are this form — a mechanical
find-and-replace fixes them:

```
{"$ref": "steps.s1.output"}         →  "{{$.steps.s1.output}}"
{"$ref": "inputs.notify_whatsapp"}  →  "{{$.inputs.notify_whatsapp}}"
```

### Valid forms

| Form | Meaning |
|---|---|
| `"{{$.inputs.<name>}}"` | a declared workflow input |
| `"{{$.steps.<id>.output.<field>}}"` | a producer's output, keeping its type |
| `"New email: {{$.steps.read.output.subject}}"` | interpolated into text |
| `{"$coalesce": ["{{$.steps.a.output.x}}", "{{$.steps.b.output.x}}"]}` | first that resolves |
| `…output.items[0].id` · `…output.items[].id` | index · projection (returns a list) |

Active roots are **`inputs` and `steps` only**. `item`, `loop`, `env`, `run` are
reserved and rejected. There is no `trigger` root — a trigger is addressed as a
step (see §1).

### A JSONata lambda returning an object collides with `{{`

`mapping_syntax` rejects any `{{` that is not a `{{$.path}}` reference — and the
natural way to write a JSONata lambda that returns an object is
`function($r) {{ "a": $r.x }}`, which opens with exactly that. The document is
rejected before anything else is checked.

One space fixes it and JSONata does not care:

```
function($r) {{ "a": $r.x }}     ❌ mapping_syntax
function($r) { { "a": $r.x } }   ✅
function($r) {( { "a": $r.x } )} ✅ — the paren form avoids it too
```

### Assignability: a typed target needs a provable source

`type_mismatch` is decided by `mapping/assignability.py`, and it is conservative:
**unprovable is a failure**. The rule is `source_types ⊆ target_types`, with two
consequences that are not obvious:

- A source that declares **no type** is assignable anywhere. That is deliberate —
  the imported catalog's output schemas are description-only, and the runtime's
  typed In-model gate validates the resolved value at dispatch. Deferred, not
  skipped.
- A source that declares a **union** proves nothing. `{"type": ["string",
  "number", "array", …]}` is the same value set as declaring no type, but it
  fails `⊆` against every narrower target. `transform.jsonata.apply` was written
  this way and so could not feed **any** typed field — the error even advised
  "reshape with a transform step", which was the step already being used. Its
  `result` is untyped now.

So when a step's output must land in a typed field, check the producer's
`output_schema` declares that type exactly, or declares none at all.

`{{...}}` holds **nothing but those references**. There is no date or expression
syntax: `{{last_monday}}`, `{{today}}`, `{{last_week.start}}` are invented and
always rejected. For a computed date add a `transform.jsonata.apply` step whose
expression does the maths with `$now()` / `$millis()` / `$fromMillis()`, then
reference its `output.result`.

Every reference must resolve to a field in the producing capability's
`output_schema`. Check with the catalog; don't guess field names.

---

## 3. Namespaces that route correctly

`_executor()` maps by ref **prefix**. Anything unrecognised falls through to
`connector` and gets POSTed to the connector service, which 400s.

| Prefix | Executor |
|---|---|
| `connector.` | connector service |
| `agent.` | agent service — **not `ai_agent.`** |
| `logic.` | in-engine |
| `human.` | gate |
| `transform.` | connector service (`transform.jsonata.apply` is a real capability) |
| `browser.` | `session.browser` — **provisioner not built yet** |

Setting `"category": "ai_agent"` does not help; the fallback checks for
`category == "agent"` exactly.

**Built-ins referenced by the wrong name** (all four are real defects in the
existing set):

| Wrong | Correct |
|---|---|
| `connector.jsonata.apply` | `transform.jsonata.apply` |
| `human.human.approval` | `human.gate.approve` |

Also available and under-used: `human.gate.collect`, `logic.condition.evaluate`,
`logic.timer.wait` — several templates hand-roll waits and branches these
already cover.

---

## 4. `metadata.json`

One file for the whole directory. `_categories` is the fixed taxonomy the
gallery renders tabs from; `seed_templates.py` **rejects** a template whose
category isn't in it.

```json
{
  "_categories": {
    "tax": "Tax & GST", "accounting": "Accounting", "payments": "Payments",
    "sales": "Sales & Marketplace", "logistics": "Logistics",
    "customer": "Customer", "people": "People",
    "compliance": "Compliance & KYC", "operations": "Operations"
  },
  "templates": {
    "tmpl_ai_product_description": {
      "description": "Turn a product photo into marketplace-ready copy — AI writes the title, description and keywords, you approve, it publishes to Flipkart and Meesho.",
      "outcome": "Live listings on Flipkart and Meesho with AI-written copy.",
      "category": "sales",
      "tags": ["catalog", "ai", "flipkart", "meesho"],
      "estimated_time": "4 min",
      "is_featured": false,
      "status": "active"
    }
  }
}
```

`description` is the gallery card; `outcome` is what the user *gets*, and is the
line that sells it. Write both from the user's side of the screen.

Everything else on the row is **derived** by `summarise()` so it cannot drift:
`required_connectors` (non-built-in providers), `step_count`, per-step labels for
the preview, `human_approval_gates`, `ai_agent_steps`, `browser_steps`. Don't
hand-write them.

---

## 5. Validation before you seed

`--dry-run` runs the real gates:

1. `WorkflowJson.model_validate()` — schema, `extra="forbid"`, step-id rules.
2. Every non-built-in `capabilityRef` diffed against
   `capability_providers_action`. Unresolved refs are a **warning**, not a
   failure — the template seeds and then fails to deploy. Read the warnings.
3. Category must be in `_categories`.

Any invalid document aborts the whole run — nothing is written.

Deeper checks run at publish, via `WorkflowMappingValidator` — `--dry-run` does
**not** run them, so a template can seed clean and fail the moment anyone deploys
it. Run them deliberately:

```bash
uv run python scripts/check_template_mapping.py --dir catalog/templates
```

Error codes worth recognising:

| Code | Meaning |
|---|---|
| `mapping_syntax` | `{{` that isn't a `{{$.path}}` reference |
| `unknown_step` / `forward_ref` | references a step that doesn't exist / runs later |
| `unknown_param` / `unknown_output_path` | not in the capability's schema |
| `type_mismatch` | source type can't satisfy the target field |
| `required_missing` | a required input has no value — becomes a setup question |
| `trigger_self_ref` / `trigger_ref_ambiguous` | trigger reading itself / one of several without `$coalesce` |
| `conditional_availability` | reads a value only produced under a guard |
| `approval_required` | a high-risk capability with no dominating approval gate |
| `capability_ref_invalid` / `capability_identity_mismatch` | not `category.provider.action`, or fields disagree with it |
| `branch_requires_condition` | `then`/`else` on a non-condition step |

---

## 6. Names, in the words the user already uses

Nothing user-facing names a technique, a library or a wire format. Not a step name,
not a capability display name, not a description, and not a configuration field.
Someone running a distribution business knows Slack, Gmail and GSTR-2B; they do not
know JSONata, cron, or a JSON payload, and a screen that says those words is telling
them how we built it instead of what it does.

**The template name is a NAME.** Short, the term the person says out loud:
`GSTR-2B Purchase Reconciler`, `MSME 45-Day Payment Watch`, `Monthly MIS Pack`. Never
a sentence about the outcome — the sentence belongs in `metadata.json`'s `outcome`.

**A step name says WHAT happens, never HOW.** `Work out yesterday's date`, not
`Yesterday`. `Read what customers owe you`, not `Money owed to you`. A bare noun
tells the reader what the value IS and nothing about the step; a bare `Today` told
25 different cards nothing at all.

**Words Indian business already uses are clearer than a translation of them**, and
shorter: GSTR-2B, e-way bill, MSME, challan, RA bill, job work, 26AS. Words only
engineers use are not.

Both maps live in one place — `Library/builder/naming.py` — and are applied by
`Library/builder/apply_naming.py`, which is idempotent and flags any surviving
jargon. Run it after generating templates; never rename inside a batch script.

### Schedules

A schedule is stored as cron and **never shown as cron, in either direction**. The
web platform's `lib/schedule.ts` is the only code that reads or writes one:
`parseCron` loads a stored schedule into words, `toCron` writes the choice back, and
`describeSchedule` renders the single sentence the product is allowed to show
("Every weekday at 9:00 AM, India time"). An expression outside its vocabulary still
describes as words, never as the raw string. The one picker is
`components/schedule-fields.tsx`. `lib/schedule.check.ts` round-trips every cron
shape this catalogue uses — run it after touching either direction.

Authoring a scheduled template still means writing a real cron in
`triggers[].input.cron_expression`; keep it inside that vocabulary
(`M H * * *`, `M H * * D`, `M H * * 1-5`, `M H D * *`, `M H1,H2 * * *`, `M */N * * *`,
`*/N * * * *`) so the picker can load it back.

---

## 7. Checklist

- [ ] filename `tmpl_<snake>.json`, `workflowId` matches the stem
- [ ] `version` is semver (`"1.0.0"`, not `"1"`)
- [ ] every reference is a `{{$.…}}` **string** — no `$ref` objects
- [ ] roots are only `inputs` / `steps`; no `{{last_monday}}`-style invention
- [ ] namespaces are `agent.` / `transform.` / `human.gate.*`, not `ai_agent.` / `connector.jsonata.*`
- [ ] a `triggers[]` entry if the name implies a schedule ("Daily…", "Morning…")
- [ ] trigger payload referenced directly — no redundant re-fetch step
- [ ] `output` declared, so the run surfaces something
- [ ] `on_failure` on every step
- [ ] `inputs[]` cover every blank a user must fill; nothing hardcoded that varies per account
- [ ] entry in `metadata.json` with a category from `_categories`
- [ ] `--dry-run` clean, and unresolved-ref warnings read and accepted
- [ ] the template name is a NAME, and every step name says what happens — no
      technique, library or format anywhere a user can read it (§6)
