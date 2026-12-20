# Authoring Dispatch — deterministic first, LLM only when needed

**Status: DESIGN, not built.** For review before implementation.

Today `conversation_service_v1`'s `WorkflowAuthoringAgent` sends **every** authoring
case through the LLM: it receives the whole workflow document and re-emits the whole
document. That is correct for genuine composition. It is waste — and added risk — for
the cases `CHAT_CASES.md` §3 already classifies as path **D**, *"deterministic (leave
these alone; they already work) … None. Pure code."*

Every mutator those cases need already exists, pure and side-effect free, in
`workflow_service/composer/workflow_refiner.py`.

---

## Why this is worth doing

Measured on this repo's own eval (`eval/authoring/model_eval.py`, gpt-5-mini,
`reasoning_effort=low`):

| Case | Today (LLM) | Deterministic |
|---|---|---|
| `S1_rename_step` | 12.0s, $0.0018 | ~0 ms, $0 |
| `S3_update_literal_param` | 12.3s, $0.0023 | ~0 ms, $0 |
| `S4_set_schedule` | 6.7s, $0.0013 | ~0 ms, $0 |
| `S6_remove_step_no_dependents` | 8.4s, $0.0013 | ~0 ms, $0 |

Cost and latency are the obvious win, but not the important one:

1. **Blast radius.** Renaming one step currently makes the model re-emit the entire
   document. On a 20-step workflow that is 20 steps' worth of transcription risk to
   change one string. The guards catch structural damage, but leaning on the safety
   net for something that never needed a model is backwards.
2. **Variance.** A deterministic path has none. No flakes, no retries, no
   `reasoning_effort` sensitivity, nothing to re-measure when the model changes.
3. **It is already the documented design.** This closes a gap between the docs and
   the shipped v1 engine, rather than inventing a new architecture.

---

## Where it sits

```
IntentAgent  ──►  IntentSummary (typed, step_refs already resolved)
                        │
                        ▼
                 Orchestrator ── intent_type ──►  authoring leg
                                                       │
                                    ┌──────────────────┴─────────────────┐
                                    ▼                                    ▼
                        AuthoringDispatcher                   WorkflowAuthoringAgent
                        (deterministic, no LLM)               (whole-doc, LLM)
                                    │                                    │
                                    └──────────────┬─────────────────────┘
                                                   ▼
                                        the SAME guard stack
                                     (workflow_service/authoring/guards.py)
                                                   ▼
                                              save_draft
```

Two rules that make this safe:

- **The dispatcher is a fast path, never a second brain.** It performs only the
  mutation the typed intent already names. It never picks a capability, never infers
  a `$ref`, never authors a condition. If it cannot do the whole request with
  certainty, it does nothing and falls through to the LLM agent.
- **Both paths pass the same guards.** A deterministic mutation is not exempt: it
  still goes through `run_guards` + catalog validation before saving. Deterministic
  means "no model decided this," not "no verification needed."

`IntentAgent` already resolves step names to stable `step_ref`s (with the
ambiguity/invented-id guards added alongside this work), which is precisely what
makes deterministic dispatch possible — the dispatcher never has to interpret a
name.

---

## Routing table

Route on typed intent data only. One `changes` entry, unless noted.

| # | Intent shape | Mutator (exists) | Notes |
|---|---|---|---|
| 1 | `action="rename"`, `target` set | `rename_step_by_id` | needs a schema change, see below |
| 2 | `action="rename"`, no `target` | `rename_workflow_name` | workflow-level rename |
| 3 | `action="modify"`, `target` set, every param a literal | `set_step_param_literal` | one call per param |
| 4 | `action="set_schedule"` | `set_workflow_schedule` | also the clear case (`cron=None`) |
| 5 | `action="add_input"` / `"remove_input"` | `add_workflow_input` / `remove_workflow_input` | |
| 6 | `operation="delete"`, `target` set, `dependents == []` | `remove_step_by_id` | dependents from `composer/scan.py` |
| 7 | `action="move"`, `target` + `position` | `move_step_by_id` | then `broken_refs`; reject if it breaks a `$ref` |

### Always falls through to the LLM

- any `parameters` entry with `ref` set (wiring is map.v1 authoring, not a literal)
- `action="add"` or `"replace"` with a `capability` (capability choice + params) —
  **note:** `add` actually splits into a self-contained case (1 change, nothing
  else touched) and an add+rewire case (≥2 changes: the new step, plus an
  existing step's params repointed at it — e.g. "create a Jira first and send
  THAT to Slack"). The `_single_change` rule already separates these correctly.
  The self-contained case IS buildable deterministically — `WorkflowJson`
  accepts a bare `capabilityRef` and derives category/provider/action itself
  (`definition/schemas/workflow_json.py:256`), and IntentAgent has already
  resolved the capability ref by this point — but it needs one new small public
  wrapper around `workflow_refiner.py`'s private `_append_step`/`_insert_step`
  (today only reachable via `add_step_from_text`, which infers from prose —
  not needed here). **Decision (user, this session): deferred**, not built in
  this pass — revisit after the shipped 7 operations are measured, rather than
  growing scope further now.
- any change mentioning a condition (`logic.condition*`), `when`, or `routes`
- `operation="create"` (nothing to preserve; genuine composition)
- a `refine`-shaped request (cross-cutting)
- **more than one `changes` entry**, unless every entry independently routes above —
  a compound edit is where remap/ordering interact, and that is the LLM's job
- `operation="delete"` where the target **has** dependents → not the fast path;
  needs the rewire/cascade decision, which is unbuilt (`CHAT_CASES.md` S7, 🟡)

---

## Two schema gaps this exposes (need decisions)

### 1. Rename is not distinguishable from setting a param called `name`

Today both look identical in the intent:

```python
# "rename the slack step to Notify Team"
{"action": "modify", "target": {"step_ref": "st_send_slack"},
 "parameters": [{"name": "name", "value": "Notify Team"}]}

# "set the slack step's name param to Notify Team"  ← same shape!
{"action": "modify", "target": {"step_ref": "st_send_slack"},
 "parameters": [{"name": "name", "value": "Notify Team"}]}
```

A dispatcher keying on `parameters[0].name == "name"` would be guessing, and would
silently mis-route any capability that genuinely has a `name` parameter.

**Proposed:** widen `WorkflowChange.action` from
`Literal["add","remove","replace","modify"]` to include the operations the catalog
already treats as distinct: `"rename"`, `"move"`, `"set_schedule"`, `"add_input"`,
`"remove_input"`. This makes routing exact instead of inferred, and mirrors the
operation vocabulary in `CHAT_CASES.md` §3 and the existing
`AuthoringOperation` union in `definition/schemas/edit_intent.py` (which already has
`RenameOperation`, `MoveStepOperation`, `SetScheduleOperation`, `EditInputsOperation`).

Cost: an `intent_prompt.md` update plus intent-eval cases per new action.

### 2. Schedule has no typed shape in the chat intent

`set_workflow_schedule` needs `cron` + `timezone`, but the intent can only carry
`parameters: [{"name": "schedule", "value": "every weekday at 9am"}]` — prose. Someone
must turn "every weekday at 9am" into `0 9 * * 1-5` plus a timezone.

Three options, and this is a real fork:

| Option | Who converts | Trade |
|---|---|---|
| **a** | `IntentAgent` emits `cron` + `timezone` as typed params | one interpretation, in the layer that owns interpretation; needs prompt work + eval cases |
| **b** | Deterministic phrase parser | `composer/scheduling/PhraseScheduleExtractor` **already exists** — reuse it; fails closed on phrasings it doesn't know, then fall through |
| **c** | Leave schedule on the LLM path | zero work; keeps a case that is otherwise pure-code on the slow path |

**Recommendation: (b), falling back to (c).** Reuses shipped code, keeps cron
generation out of the model, and degrades safely — an unparseable phrase just goes
to the LLM instead of producing a wrong cron. (a) is the better long-term answer if
we want the timezone to come from user/account context rather than a parser.

---

## Verification

The point of the change is *no model call*, so that is what the tests must assert —
not merely that the output is correct.

1. **Unit** (`tests/unit/`): one test per routing-table row — mutation applied
   correctly, and every fall-through condition returns "not handled." Pure, no model.
2. **A model-call counter in the eval.** Extend `eval/authoring/model_eval.py` with a
   provider wrapper that counts `get_model()`/request calls, and assert
   `model_calls == 0` for the S1/S3/S4/S6 catalog cases. Without this the eval would
   still pass while silently going through the LLM — the regression would be
   invisible in a pass/fail column.
3. **Guards still run.** A deterministic mutation that would break a `$ref` (e.g.
   routing-table row 7) must still be rejected. Add a guard-eval case asserting the
   dispatcher's output is guard-checked, not trusted.
4. Re-run all three authoring corpora: same pass rates, materially lower total cost.

---

## Open questions for review

1. Widen `WorkflowChange.action` (gap 1)? Without it, rename cannot be routed
   deterministically without guessing.
2. Schedule conversion: (a), (b), or (c)?
3. Should the dispatcher live in `conversation_service_v1/chat_engine/authoring/`
   (chat owns its dispatch) or in `workflow_service/authoring/` next to the guards
   (workflow owns document mutation)? Leaning the latter — the mutators and guards
   both live there, and a second consumer (API, not chat) would want the same
   dispatch.
4. Ship deterministic S1/S3/S4/S5/S6 first and defer S2 move + S7 remove-with-dependents,
   or all at once?
