# Authoring flow eval

Evaluates the whole-document authoring flow: the Workflow Authoring Agent returns a
complete `workflow.v1` document, a deterministic guard stack accepts or rejects it,
and only an accepted document is persisted.

That flow has two independently-failable halves, so there are two evals.

## 1. Guard efficacy — no model, runs anywhere

```bash
uv run python -m eval.authoring.guards_eval
```

Feeds `cases.GUARD_CASES` straight to the guards. **Every candidate is
schema-valid** — pydantic accepts all of them — so this measures the only thing
standing between a plausible-looking document and storage:

| Metric | Why it matters |
|---|---|
| **false accepts** | a wrong workflow gets saved silently. The failure that has no other backstop. |
| false rejects | a legitimate edit the agent can never complete — the product stops working |
| misattributed | caught, but the model is handed a correction describing the wrong mistake |

Exit code is non-zero on any false accept or false reject. Misattribution warns
only: it's a message-quality problem, not a safety one.

This is the half that belongs in CI. Current: **15/15, 0 false accepts, 0 false
rejects, 0 misattributed.**

## 2. Live model — needs a provider key

```bash
EVAL_MODEL=gpt-5-mini EVAL_RUNS=3 uv run python -m eval.authoring.model_eval             # default corpus
EVAL_MODEL=gpt-5-mini EVAL_CORPUS=parity  uv run python -m eval.authoring.model_eval     # AP1-AP12 parity
EVAL_MODEL=gpt-5-mini EVAL_CORPUS=catalog uv run python -m eval.authoring.model_eval     # full CHAT_CASES.md
EVAL_CASE=M_insert_and_rewire_consumer uv run python -m eval.authoring.model_eval
```

Runs the **real** `WorkflowAuthoringAgent` — production prompt, production guards,
production output validator — against a fake workflow port, so nothing touches a
database while everything the model sees is what ships.

- `EVAL_MODEL` overrides just the model name (same provider/key as `.env`)
- `EVAL_CORPUS` selects which case set: `default` (`cases.MODEL_CASES` — adversarial
  + the cases used while building the guards), `parity` (`cases.PLAN_PARITY_CASES`
  — AP1-AP12, see below), or `catalog` (`cases_catalog.CATALOG_CASES` — one case per
  authoring-relevant row of `docs/architecture/CHAT_CASES.md`)
- `EVAL_RUNS` (default 3) runs each case N times, because **a flow that passes
  1-in-3 is not passing** and single-shot scoring hides exactly that
- `EVAL_CASE` narrows to one case while iterating on the prompt
- `EVAL_TIMEOUT` (default 90s) — per-run ceiling; a case rarely needs this long,
  but reasoning-heavy conditions can

### Failure taxonomy

Read from the agent's own structlog rejection events (`capture_logs`), not
inferred from call counts — so each bucket carries the model's real correction
text, and a failure that never reached the guards is distinguishable from one
the guards caught:

| Bucket | Meaning |
|---|---|
| `schema_reject` | never produced a parseable `workflow.v1` at all (no guard ever ran) |
| `guard_reject` | parsed, but no attempt cleared the guard wall |
| `catalog_reject` | cleared the guards; the catalog refused the capability |
| `expectation` | saved a well-formed document that means the **wrong thing** (names which expectation) |
| `timeout` | no answer inside `EVAL_TIMEOUT` |
| `error` | anything else |

A `FLAKY` case (passes sometimes) is reported separately from `FAIL` — the
distinction the existing `scripts/eval` harness can't make.

### Cost

Per-case and cumulative $ cost, reusing `scripts/eval/run.py`'s `PRICING_PER_1M`
table (not a second copy) — priced by tokens read off the actual `RunResult`, not
estimated. A run that never completes (timeout, retries exhausted) carries no
usage data from pydantic-ai, so its cost is reported as **unpriced**, never
silently counted as $0.

### `reasoning_effort` (measured, then shipped)

`EVAL_REASONING_EFFORT=low` A/B'd against the provider default on all three
corpora, gpt-5-mini, same cases:

| Corpus | default | `low` | cost |
|---|---|---|---|
| `default` (10) | 10/10 | 10/10 | $0.0453 → $0.0278 (−39%) |
| `parity` (10) | 10/10 | 10/10 | $0.0329 → $0.0212 (−36%) |
| `catalog` (20) | 19/20¹ | **20/20** | $0.0625 → $0.0355 (−43%) |

¹ that failure was `C1`, a bug in the case itself, since fixed.

**No accuracy cost, ~40% cheaper, 2-3× faster** (vague-threshold 95s → 28.7s;
AP6 conditional 60.4s → 34.6s). Critically `wall saves: 0` on every corpus —
reduced reasoning did **not** push more work onto the deterministic guards, which
was the specific risk worth checking for a generation task this structured.

Now the shipped default via `Settings.conversation_reasoning_effort` → folded into
`conversation_llm` → `resolve_adapter` turns it into provider settings, so both
agents get it from the provider and neither re-derives it. Override per-consumer
with `CONVERSATION_LLM__REASONING_EFFORT`, which wins over the shared default.

## 3. Intent agent — live, the layer the other two skip

```bash
EVAL_MODEL=gpt-5-mini EVAL_RUNS=3 uv run python -m eval.authoring.intent_eval
EVAL_CASE=I_ask_ambiguous_same_capability uv run python -m eval.authoring.intent_eval
```

Both corpora above hand the authoring agent an **already-resolved**
`IntentSummary`, so nothing in them exercises classification, step-target
resolution, or the clarification contract. Two real bugs lived exactly there this
session (a silently-guessed step target; a `ready:false` turn with nothing to
answer), and both were **intermittent** — found by eyeballing a handful of manual
runs, which isn't a measurement. This makes them measurable.

Scores **contracts, not phrasing** — the model may word a question however it likes:

| Contract | Holds when |
|---|---|
| `resolve` | named the expected `step_ref` AND did not ask *which* step (a **confirmation** question is fine — the confirmation gate mandates one on every edit; only a which-step question fails) |
| `ask` | did not commit to a step, asked, and actually offered the candidates |
| `no_invent` | referenced no step id the workflow lacks (shares the production `_unknown_step_refs` helper, so eval and guard can't drift) |
| `answerable` | `ready:false` always carries ≥1 clarification item |

Notes on cost/latency, both measured rather than assumed:

- **~$0.014 and ~110s per run** on an ambiguity case — roughly **10× the authoring
  eval's per-run cost**, because the reasoning model thinks hard about ambiguity.
  Hence `EVAL_RUNS` defaults to 3 here, not 5.
- `DEFAULT_TIMEOUT` is 240s: this agent makes 2+ tool calls per attempt
  (`fetch_intent_schema`, `find_capabilities`) and `retries=2` can triple that.
  90s reported genuine passes as timeouts.
- Cases run **concurrently** (8 at a time, like `scripts/eval/run.py`); the runs
  within one case stay sequential. Sequential-everything was ~1.5h.

## Cases

Four corpora, all in this package:

| File | Corpus | Cases | Purpose |
|---|---|---|---|
| `cases.py` | `MODEL_CASES` (default) | 10 | Built alongside the guards; includes the adversarial cases the existing `scripts/eval` harness documents as missing (prompt injection, a vague threshold that must not be fabricated, non-English input) |
| `cases.py` | `PLAN_PARITY_CASES` (`parity`) | 10 | The exact AP1-AP12 scenarios from `scripts/eval/authoring_plan_cases.py`, rebuilt as real `WorkflowJson` documents (the original cases are step/capability TEXT descriptions, not JSON) — lets the whole-document and atomic-plan approaches be compared on identical scenarios. AP7/AP8 excluded (see file docstring — IntentAgent/preflight scope, not authoring's) |
| `cases_catalog.py` | `CATALOG_CASES` (`catalog`) | 20 | One case per authoring-relevant row of `docs/architecture/CHAT_CASES.md`: C1-C2, S1-S7, E1-E7, K1/K2/K4/K5. K3 excluded (same reason as AP7/AP8) |
| `intent_cases.py` | `INTENT_CASES` (used by `intent_eval.py`) | 10 | The `IntentAgent` layer: unambiguous targets that must resolve silently, ambiguous ones that must ask, an invented-id case, `information`/`explain_step` (which resolves `step_id` the same way), and no-workflow turns where step context is suppressed entirely |

Every case carries a `why` quoting its source row — a case whose purpose isn't
written down gets "fixed" by loosening it instead of investigated.

## Relationship to `scripts/eval/`

`scripts/eval/run_authoring_plan.py` evaluates the **typed-plan** contract
(`WorkflowAuthoringPlan` + discriminated operations) — a different authoring
approach, where the model emits operations and a compiler produces the document.
This directory evaluates the **whole-document** approach that
`conversation_service_v1` actually ships. Both are valid to measure; they are not
the same flow and their numbers are not comparable.
