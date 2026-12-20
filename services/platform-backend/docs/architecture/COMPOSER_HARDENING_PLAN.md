# Composer Hardening Plan

Status: **DESIGN APPROVED** (2026-07-18) · Companion to `CHAT_ENGINE_HARDENING_PLAN.md`
(which covers the conversation layer; this doc owns the composer/graph restructure).

## 0. Delivery status (2026-07-18, branch `refactor/conversation-service`, uncommitted)

- ✅ **Slice 1 — `dependency_scan` + remove-with-dependents guard.** New pure
  `composer/scan.py` (map.v1 dependency scanner reusing `repkate_contracts` primitives:
  `dependents` / `broken_refs` / `broken_refs_after_removal` / `dependency_scan`, across
  $ref/$template/$coalesce/when/routes/substeps; routes correctly inverted). Wired into
  the `remove_step` conversation tool: a removal with dependents now fails fast with a
  precise `validation_failed` outcome naming the orphaned steps (was: silently applied →
  dangling $refs → confusing downstream error). 15 scanner tests + 1 tool test. Suite
  690 green (was 674), ruff + mypy clean. NOTE: deterministic cascade-remove/rewire still
  deferred — blocked by `_validate_remove_step` (single-op rail); needs MapParams (§5).
- ✅ **Slice 2 — anchored `add_step` placement.** Closes the append-only gap (case 2/8):
  `workflow_refiner.add_step_from_text` gained `after`/`before` kwargs + `_insert_step`;
  `AddStepArgs` + the `add_step` tool signature gained optional `after`/`before`; the
  handler resolves the anchor (id/name), picks placement, and builds the intent with
  `placement`+`anchor_step_id` (the verbatim rail's `_validate_add_step` already accepts
  before/after). Unknown anchor → clarification, no job. 3 tests. Suite 693 green, ruff +
  mypy clean. NOTE: a newly-inserted step that CONSUMES upstream output still lands with
  empty params (needs MapParams wiring, §5) — placement is fixed, data-mapping is not.
- ✅ **Slice 3 — `complete_step` scoped data-wiring engine (MapParams core).** The engine
  half of MapParams: `ComposerPort.complete_step(doc, target_step_id)` + `LlmComposer`
  impl (planner run on a NEW scoped `complete_step.md` prompt → finalize → hard scope
  guard → whole guarded doc, or a pass-through `ClarificationRequest` when a literal must
  come from the user). New pure `composer/scoped_edit.py::assert_scoped_to_steps` — the
  reusable "changed only the allowed step(s)" wall (ignores derived `requirements`,
  compares against the assembled baseline so normalization isn't misread as drift).
  `DeterministicComposer.complete_step` = no-op fallback (can't infer wiring without a
  model). 10 tests (guard + fake-planner routing). Suite 703 green, ruff + mypy clean.
  NOTE: engine + guard only — NOT yet wired into a node/tool; the graph-node + operation
  dispatcher wiring (and its live-LLM validation) is the next slice.
- ✅ **Slice 4 — agent-solidity L3 lie-guard extension.** `_has_ungrounded_action_claim`
  (results.py) now also catches step-level false claims ("I've added/removed/connected the
  step", "we've scheduled the workflow") — verbs added/removed/deleted/renamed/connected/
  wired/scheduled + `steps?`/`schedules?` context. 4 parametrized tests. Suite 707 green.
  NOTE: the rest of §11 (continue_operation tool, pending-state injection, world-gate
  redirect phrases, publish-while-gated refusal) is coupled to the gate-redirect/resume
  rework and needs a running orchestrator to validate end-to-end — deferred to an
  environment where the durable resume path can be exercised. (Publish blockers are
  already surfaced downstream by the deploy graph's Validate node, so no tool-level
  preflight is needed there.)
- ✅ **Slice 5 — typed dispatcher (node-refactor sub-slice 1).** New
  `deployment/graph/dispatcher.py`: `WorkflowOperation` StrEnum (create/revalidate/edit/
  deploy) + `operation_for_command` + `entry_node_for_operation` — the ONE typed routing
  table. `OrchestrationState.operation` derives from the wire `command`; `_after_intake`
  delegates to `entry_node_for_operation`, `_after_validate` + `IntakeNode` route on the
  typed operation (was scattered magic strings across `_build_state`/`_after_intake`/
  `IntakeNode`). Behavior-preserving: all 62 graph/lifecycle tests pass unchanged + 9 new
  dispatcher tests. Suite 716 green, ruff + mypy clean. NEXT sub-slice (the node SPLIT —
  Plan/Patch/MapParams as distinct nodes) needs the live-LLM nodes to be worth it, so it's
  deferred to an LLM-capable env; the routing spine is now typed and centralized for it.

- ✅ **Slice 6 — v2 restructure, mechanical sub-slices (bucket D, file layout).** FOUR
  verified moves toward the §3 tree, each keeping 716 green + ruff/mypy clean:
  (a) **`deployment/` → `orchestration/`** package rename — the module was already named
  `WorkflowOrchestrationServiceModule`; only the dir was misnamed. All absolute + relative
  import sites repointed, no guardrail/golden refs to the dir. (b) **edit semantics →
  `composer/edits/`** (`change_preview` + `edit_validation`, both pure over `definition/`).
  (c) **compose nodes → `composer/nodes/`** (`ComposeNode`/`RefineNode`). (d) **`ValidateNode`
  → `validation/node.py`** (the shared station) — kept OUT of `validation/__init__` so the
  widely-imported mapping validator never transitively pulls orchestration. Pattern: node
  base classes are leaf modules so no runtime cycle; import-linter has no intra-
  workflow_service cycle contract.
  REMAINING D — deploy extraction is NOT a clean mechanical move (deferred, best done WITH
  the two-graph split): `provisioner/node.py` imports a sibling (`event_bridge`);
  `provisioning/` is a whole service module (router/workers/repos/module reg), not
  "backends"; `ScheduleNode`/`CompleteNode` sit in a shared `graph/nodes.py` referenced by
  tests. Plus the behavioral pieces: **agui_translator ownership-flip** + the **two-graph
  split** (both need a running orchestrator) — the two-graph split is what removes the
  composer↔orchestration mutual dependency the file moves currently leave in place.

- ✅ **Slice 7 — `move_step` tool (dependency-aware reordering).** New deterministic
  `move_step_by_id` mutator + full tool wiring (`MoveStepArgs`, ToolSpec/registrar +
  manifest, `("step","move")` route, `move_step.md`, `StepTools.move`). Rides the existing
  verbatim rail (`_validate_move_step` already supported it). The novel bit: a
  `broken_refs` post-check REJECTS a reorder that would run a step before one whose output
  it reads (most tools reorder blindly) — fail fast, no job, exact conflict named. Also
  guards anchor==target and unknown target→clarification. 5 tests. Suite 721 green, ruff +
  mypy clean.

- ✅ **Slice 8 — `rename` tool (step + workflow).** One deterministic tool: `node_id`
  given → rename that step via `modify_step`; omitted → rename the whole workflow via
  `rename_workflow`. New `rename_workflow_name` mutator (reuses existing `rename_step_by_id`);
  full wiring (`RenameArgs`, ToolSpec/registrar + manifest, `("draft","rename")` route,
  `rename.md`, `StepTools.rename`). Rides the verbatim rail; both intents carry the required
  `requested_change`. Guards no-op rename + unknown step→clarification. 4 tests. Suite 725
  green, ruff + mypy clean. (Reminder: any new tool MUST also be added to the hardcoded
  `registered_names` manifest inside `register_tools`, else the smoke test + engine setup
  fail.)

- ✅ **Slice 9 — `update_step` literal-param tool (case 6 → Patch).** Deterministic
  `set_step_param_literal` mutator + full wiring (`UpdateStepArgs{node_id,param,value}`,
  ToolSpec/registrar + manifest, `("step","update")` route, `update_step.md`,
  `StepTools.update`). Sets ONE param to a LITERAL via the verbatim rail (modify_step
  intent) — NOT `{$ref}` wiring (that stays MapParams/LLM). Guards no-op + unknown
  step→clarification. Also corrected the stale steps.py docstring (param edits are NOT
  "LLM-only" — literals are deterministic Patch). Per the user's architecture check: the
  add/remove/move/rename/update-literal tools ARE the case-matrix **Patch** ops (all no-LLM,
  verbatim rail); the distinct `PatchNode` graph node is deferred with the node-split.
  3 tests. Suite 728 green, ruff + mypy clean.

- ✅ **Slice 10 — `update_schedule` + `update_inputs` tools (case 12 → Patch).**
  `set_workflow_schedule` (set/clear cron+tz, preserves `input_json`) + `add_workflow_input`
  / `remove_workflow_input` mutators; full wiring (`UpdateScheduleArgs`/`UpdateInputsArgs`,
  ToolSpecs/registrars + manifest, `("draft","schedule")` + `("draft","inputs")` routes,
  prompts, `StepTools.set_schedule` / `edit_inputs`). Agent translates NL→cron. Guards
  clear-when-none + add-dup + remove-missing. 4 tests. **This completes the deterministic
  Patch toolset: add/remove/move/rename/update_step/update_schedule/update_inputs.** Suite
  732 green, ruff + mypy clean. (Recovery note: all slices 1–10 were briefly hidden by a
  GitHub-Desktop auto-`git stash`; recovered via `git stash pop` — clean tree ≠ no work,
  check `git stash list` first.)

- ✅ **Slice 11 — connected inserts (MapParams wiring, case 3).** `StepTools.add` runs the
  composer's scoped `complete_step` on the newly-inserted step (via `services.workflow_composer`)
  so it lands wired from upstream outputs instead of empty. Graceful fallback: self-contained
  (`ScopedEditError`) / composer-unavailable → unwired (still valid; validation surfaces a real
  missing input); missing literal → `ClarificationRequest` → asks, no job. `_wire_new_step`
  helper, tested with `_FakeComposer`. NOTE: this delivers case-3 wiring from the conversation
  tool (pragmatic); the plan's canonical home is a graph MapParams node (the node-split).
  Cascade-remove (case 5) deferred: the verbatim rail's per-intent validation rejects
  multi-removal, so rewire/remove-both needs a HITL gate, not a one-shot patch. 3 tests, 735 green.

- ⬜ **Target extension — atomic authoring plans.** The delivered slices still expose
  singular tool intents and one-target mapping. Compound insert/remap, first-class
  replacement, plan-local step keys, multi-target scoped mapping, dependent repair, and
  explicit transformer insertion remain design work. The canonical contract is in
  `CHAT_CASE_WORKFLOW_AUTHORING.md`; do not mark those cases complete based only on the
  one-step `complete_step` path.

## 1. Problem

The composer is the one part of the authoring line that is NOT graph nodes: `ComposeNode`
is a single opaque `await composer.compose()` hiding a multi-stage pipeline (shortlist →
agent → output-validator/ModelRetry). Consequences:

- **Silent** — no per-stage progress while it works.
- **Questions only at the end** — it can't pause mid-mapping to ask "which channel?";
  it can only finish or return one terminal ClarificationRequest.
- **Resume re-runs EVERYTHING** — answering a clarification triggers a fresh full-doc
  LLM compose (cost + drift risk in steps the user never mentioned).
- The deterministic step tools (add/remove) can do structure but **cannot wire data**
  (map.v1 `{$ref}` params) — an added "email the report" step lands disconnected.
- Structure bugs: the authoring line lives under a misnamed `deployment/`; the composer
  is split across `composer/` (engine) and `deployment/composer/` (nodes); the AG-UI
  translator lives on the workflow side; two identical ConversationPushAdapters exist.

Ground truth (verified): the orchestration graph **is already LangGraph**
(`deployment/graph/runner.py` — StateGraph + conditional edges, compiled WITHOUT a
checkpointer). HITL = custom durable-job interrupt (`ctx.interrupt` → awaiting_input +
UserInteraction) with resume-by-re-entry. Per-node FE progress is automatic once node
names are registered in `progress/step_emit.py`. `langgraph-checkpoint-postgres` is
installed but deliberately unused (the M5 decision rejected the checkpointer — a second
source of paused-state truth — NOT LangGraph itself).

## 2. Principles

- **One submodule = one job.** Flows own ALL their nodes; the machine owns zero
  business nodes.
- **One user mutation = one atomic authoring plan.** A plan may contain multiple ordered
  operations, but it owns one ledger record, one candidate document, and one saved version.
- **Structure is deterministic; mapping is composer work — but SCOPED, never whole-doc.**
- **IDs are executable identity.** Existing steps use stable IDs; names are labels. New
  steps use plan-local keys that a pure compiler replaces with permanent IDs before save.
- **Mapping and transformation are different.** Direct refs/templates are bindings;
  deterministic shape changes and semantic changes are explicit workflow steps.
- **The model proposes relationships; code derives impact.** `affected_step_ids` comes
  from the mutation/dependency compiler, never from the LLM.
- **Idempotent stages:** every node persists its output on the job row; resume re-enters
  the owning graph and completed stages SKIP (no checkpointer, no second truth source).
- **Expected failures are outcomes**, raised as gates or returned typed — never generic
  exceptions.
- The LangGraph checkpointer stays a documented V2 fallback only.

## 3. Module tree (final)

```
workflow_service/
├── definition/     schemas · models · repos · WorkflowApiService        (unchanged)
├── catalog/        capabilities                                        (unchanged)
├── composer/       FLOW #1 — build/edit a draft (owns its WHOLE graph)
│   ├── graph.py        compose graph assembly + routing
│   ├── nodes/          LoadTemplateNode · PlanNode · PatchNode · MapParamsNode
│   │                   · RefineNode · SaveDraftNode
│   ├── engine/         planner (LLM) · prompts · deterministic fallback
│   ├── authoring.py    WorkflowAuthoringPlan + discriminated operation contracts
│   ├── mutation_compiler.py  local IDs · candidate patch · affected-step derivation
│   ├── mutators.py     surgical step ops (today's workflow_refiner)
│   ├── scan.py         dependency_scan(doc, target) → {needs_inputs, broken_refs}
│   ├── mapping/        binding planner · local-ref rewrite · transform decision ladder
│   ├── edits/          edit_validation (scoped-diff guard) · change_preview
│   └── ports.py        ComposerPort: compose · refine · complete_steps
├── validation/     SHARED station — mapping validator · readiness · ValidateNode
├── deployment/     FLOW #2 — take a draft live (owns its whole graph + infra)
│   ├── graph.py        deploy graph assembly
│   ├── nodes/          ProvisionNode · ScheduleNode · PromoteNode
│   └── backends/       docker · kubernetes · …        (absorbs provisioning/)
├── orchestration/  THE MACHINE — zero business nodes
│   ├── runner.py       LangGraph compile/invoke wrapper
│   ├── state.py · context.py · base.py
│   ├── primitives/     GateNode (generic pause: select/confirm/connect_ref/
│   │                   collect_input/otp, TTL) · FailNode
│   ├── jobs/           dispatcher (job.operation → graph) · workers
│   │                   · gate_reaper (+ stale-op sweep) · progress
│   └── adapters/       drafts · billing · scheduler · notifications · interactions
│                       · conversation_events (the ONE push adapter — domain events out)
└── runs/           deployed-workflow execution (separate flow; its push-adapter twin
                    deleted, uses the shared adapter)

conversation_service/delivery/   ingress · translator.py (agui_translator MOVES here —
                                 AG-UI is the conversation's wire language; workflow
                                 pushes plain domain events) · sse · publisher
```

Notable deletions/dissolutions:
- **intake node — DELETED** (it was only routing; the dispatcher picks the graph).
- **ClarifyNode — DISSOLVED** (a workaround for the opaque composer; questions now
  raise from inside Plan/Patch/MapParams via the shared Gate primitive).
- **AwaitingInputNode → orchestration/primitives/GateNode** (generic).
- **provisioning/ module → deployment/backends** (infra layer lives with its flow).
- **agui_translator → conversation_service/delivery/translator.py**; the two identical
  ConversationPushAdapters collapse into one domain-events adapter.

## 4. Dispatcher — operation routing (first-class enum on the job)

`job.operation` replaces today's "one edit command + free text" folding:

```
create_text        → COMPOSE graph @ Plan
create_template    → COMPOSE graph @ LoadTemplate
authoring_plan     → COMPOSE graph @ Patch          (one or many typed operations)
add_step           → COMPOSE graph @ Patch
remove_step        → COMPOSE graph @ Patch
move_step          → COMPOSE graph @ Patch
rename             → COMPOSE graph @ Patch          (step or workflow rename)
update_schedule    → COMPOSE graph @ Patch          (top-level doc fields)
update_inputs      → COMPOSE graph @ Patch
update_step_params → COMPOSE graph @ MapParams      (literal fast-path or scoped LLM)
connect_steps      → COMPOSE graph @ MapParams      (target = destination step)
refine             → COMPOSE graph @ Refine         (genuinely cross-cutting only)
revalidate         → COMPOSE graph @ Validate       (the continue-after-connect entry)
deploy             → DEPLOY  graph @ Validate
(delete/cancel are orchestrator commands, not graph entries)
```

The named single-operation commands remain compatibility/front-door adapters. Before the
job starts, each is normalized into a one-operation `WorkflowAuthoringPlan`. Compound chat
requests go directly to `authoring_plan`; they are not dispatched as multiple jobs.

`PatchNode` invokes the pure `MutationCompiler` to allocate permanent IDs for local step
keys, apply ordered mutations to a candidate copy, rewrite typed references, and derive the
mapping scope. The compiler has no LLM and performs no persistence.

## 5. COMPOSE graph — full node tree

```
                          dispatcher (orchestration/jobs)
                                      │
   ┌──────────────┬──────────────────┼─────────────────┬──────────────┬───────────┐
   │create_text   │create_template   │add/rm/move/     │update_params │refine     │revalidate
   │              │                  │rename/schedule  │connect_steps │(cross-cut)│(continue)
   ▼              ▼                  ▼                 │              ▼           │
┌─────────┐  ┌──────────────┐  ┌───────────┐           │        ┌──────────┐      │
│ Plan    │  │ LoadTemplate │  │  Patch    │           │        │ Refine   │      │
│ LLM:    │  │ no LLM:      │  │ no LLM:   │           │        │ whole-doc│      │
│shortlist│  │ TemplateStore│  │ mutators  │           │        │ LLM      │      │
│+skeleton│  │ (pre-wired)  │  │ insert/   │           │        │ fallback │      │
│persisted│  └──────┬───────┘  │ delete/   │           │        └────┬─────┘      │
│ on job  │         │          │ move/     │           │             │            │
└────┬────┘         │          │ rename/   │           │             │            │
     │              │          │ schedule  │           │             │            │
     │              │          └─────┬─────┘           │             │            │
     │              │       dependency_scan (scan.py)  │             │            │
     │              │          ├─ broken refs ──► GATE │             │            │
     │              │          │  "rewire / remove     │             │            │
     │              │          │   both / cancel?"     │             │            │
     │              │          ├─ needs wiring ──┐     │             │            │
     │              │          └─ clean ────────┐│     │             │            │
     ▼              │                           ││     ▼             │            │
┌────────────────────────────────────────────┐ ││ (direct entry)     │            │
│                MapParams                   │◄┼┘◄────┘              │            │
│  per-step wiring:                          │ │                     │            │
│  1. literal fast-path (no LLM): catalog    │ │                     │            │
│     schema says plain literal + value      │ │                     │            │
│     known → set deterministically          │ │                     │            │
│  2. scoped complete_steps (LLM): wire ONLY │ │                     │            │
│     compiler-derived affected step inputs  │ │                     │            │
│     outputs; unrelated-steps guard =       │ │                     │            │
│     ModelRetry constraint                  │ │                     │            │
│  create loops per step; missing literal →  │ │                     │            │
│  GATE "which Slack channel?"               │ │                     │            │
└──────────────────────┬─────────────────────┘ │clean                │            │
                       │◄──────────────────────┴─────────────────────┘            │
                       ▼                                                          │
               ┌──────────────┐◄──────────────────────────────────────────────────┘
               │   Validate   │   ← validation/ (the SHARED station)
               └──────┬───────┘
          ready?      │      not ready (missing connection)?
       ┌──────────────┴──────────────┐
       ▼                             ▼
┌─────────────┐               ┌────────────┐
│  SaveDraft  │──► END        │    GATE    │──► END (paused; durable, TTL)
│ (immutable  │  draft_ready  │ connect_ref│    resume: op=revalidate re-enters
│  version)   │  + chips      └────────────┘    @ Validate; persisted stages SKIP
└─────────────┘
any node error ──► FAIL ──► END (system_failure ending — guaranteed)
```

Gate points in this graph: **Patch** (broken dependents), **MapParams** (missing
literal), **Validate** (unconnected provider) — plus Plan may gate on a capability
clarification (replacing today's terminal ClarificationRequest).

## 6. DEPLOY graph — full node tree

```
dispatcher (op = deploy)
        │
        ▼
┌──────────────┐        not ready / blockers?     ┌────────────┐
│   Validate   │────────────────────────────────► │    GATE    │──► END (paused)
│  (SHARED)    │                                  │ connect_ref│  "connect WhatsApp
└──────┬───────┘                                  │ /blockers  │   before publishing"
       │ ready                                    └────────────┘  resume → re-enter
       ▼                                                          @ Validate
┌──────────────┐
│  Provision   │  runtime container via deployment/backends (docker · k8s)
└──────┬───────┘
       │ workflow.scheduler present?
   ┌───┴────────┐
   │ yes        │ no
   ▼            │
┌──────────┐    │
│ Schedule │    │  register triggers
└────┬─────┘    │
     ▼          ▼
┌─────────────────────┐
│      Promote        │──► END  published ✓ (final message + chips)
│ draft → live; pins  │
│ the EXACT reviewed  │
│ version; old live → │
│ superseded          │
└─────────────────────┘
any node error ──► FAIL ──► END (system_failure ending)
```

## 7. Node inventory (complete)

| Node | Module | Job | LLM? | Can gate? |
|---|---|---|---|---|
| Plan | composer/nodes | shortlist + step skeleton (create_text) | yes | capability clarification |
| LoadTemplate | composer/nodes | template → pre-wired doc | no | — |
| Patch | composer/nodes | insert/delete/move/rename/schedule/inputs surgery | no | broken-dependents ask |
| MapParams | composer/nodes | wire target step(s): literal fast-path, else scoped complete_step | scoped | missing literal |
| Refine | composer/nodes | whole-doc edit (case 11 only) | yes | via composer clarification |
| SaveDraft | composer/nodes | persist immutable version (compose terminal) | no | — |
| Validate | validation/ | mapping + readiness check (SHARED) | no | connect_ref |
| Provision | deployment/nodes | runtime container via backends/ | no | — |
| Schedule | deployment/nodes | register triggers | no | — |
| Promote | deployment/nodes | exact-version draft→live (deploy terminal) | no | — |
| Gate | orchestration/primitives | generic durable pause (all kinds, TTL) | no | IS the gate |
| Fail | orchestration/primitives | error → terminal system_failure | no | — |

## 8. Case matrix → path (base cases plus compound extensions)

| # | Case | Path |
|---|---|---|
| 1 | create from text | Plan → MapParams(loop) → Validate → SaveDraft |
| 1b | create from template | LoadTemplate → Validate → SaveDraft |
| 2 | add self-contained step | Patch → (scan clean) → Validate → SaveDraft |
| 3 | add step consuming upstream output | Patch → MapParams(target) → Validate → SaveDraft |
| 4 | remove, no dependents | Patch → Validate → SaveDraft |
| 5 | remove with dependents | Patch → GATE(rewire/remove-both) → MapParams(repairs) or Patch → Validate → SaveDraft |
| 6 | update literal param | MapParams(literal fast-path, no LLM) → Validate → SaveDraft |
| 7 | remap / swap capability | MapParams(scoped LLM) → Validate → SaveDraft |
| 7b | replace step, preserve ID/position | MutationCompiler → Patch → MapParams(affected consumers) → Validate → SaveDraft |
| 8 | move step | Patch → scan → (refs broken? MapParams(repair)) → Validate → SaveDraft |
| 9 | rename step/workflow | Patch → Validate → SaveDraft |
| 10 | connect steps explicitly | MapParams(target=destination) → Validate → SaveDraft |
| 11 | cross-cutting refine | Refine → Validate → SaveDraft |
| 12 | schedule / workflow-inputs | Patch → Validate → SaveDraft |
| 13 | insert steps and remap a downstream consumer atomically | MutationCompiler → Patch → MapParams(affected set) → Validate → SaveDraft |
| 14 | incompatible schemas need deterministic reshaping | MutationCompiler inserts `transform.jsonata@v1` → MapParams → Validate → SaveDraft |

## 9. Resume semantics — the entry rules (why re-entry beats a checkpointer)

A checkpointer resumes AFTER the pause point — which inherently TRUSTS the answer. But
"I connected it" is a claim about the world, not data; claims must be re-verified. The
canonical failure a checkpointer causes: create → validate → gate("connect GST") → user
clicks Continue → checkpointer proceeds to save/provision WITHOUT anyone re-checking the
connection. Re-entry re-runs the checking node instead.

**Rule: where resume enters depends on the KIND of question the gate asked.**

1. **World-verification gates** ("connect X", deploy blockers) → resume at the CHECKING
   node (Validate). Never trust the claim; re-check reality; re-gate with whatever is
   STILL missing (partial-connect re-gate — already tested behavior today).
2. **Data gates** ("which channel?", "rewire or remove both?", capability clarification)
   → resume at the ASKING node with the answer folded in; prior stages skip (outputs
   persisted on the job); the path still flows through Validate afterward.
3. **Approval gates** ("apply changes?", "publish?") → resume at the CONSUMING action,
   which FIRST re-checks freshness (draft content hash vs the version reviewed); stale →
   refuse + re-preview, never apply.

**Two universal safety nets:**
- EVERY resume path re-passes Validate before any consequential node (SaveDraft /
  Provision / Promote) — catches time-passed staleness: expired tokens, disabled
  capabilities, concurrent edits.
- Deploy side-effect nodes (Provision/Schedule/Promote) are idempotent (ensure
  semantics) — a re-entered deploy never double-provisions.

Gate → resume-entry table:
| Gate raised at | Kind | Resume entry | Re-checked |
|---|---|---|---|
| Validate (compose) connect_ref | world | Validate | real connection state; re-gate remaining |
| Validate (deploy) blockers | world | Validate | same — never skips to Provision |
| MapParams missing literal | data | MapParams | folds answer; unmapped steps only; → Validate |
| Patch broken-dependents choice | data | Patch | apply strategy → re-scan → repairs → Validate |
| Plan capability clarification | data | Plan | re-plan with answer (no skeleton existed) |
| Approval (apply/publish) | approval | consuming action | base content hash; stale → re-preview |
| Gate TTL-expired (reaper cancelled) | — | nowhere | honest "nothing to continue" |
| User barge-in instead of answering | — | NEW job | prior gated job superseded (exists) |
| Deploy failed mid-provision | — | new deploy @ Validate | idempotent provision |

Worked staleness case: user answers a DATA gate ("#finance") three days later, but the
GST token expired meanwhile → MapParams resumes with the channel → flows into Validate →
Validate catches the dead connection → world-gate raises. Data-gate resumes can never
bypass the world-check, because every road funnels through Validate.

Mechanics: each stage persists its output on the job row (skeleton / patched doc /
mapped doc) + the job records the raising node & gate kind; the dispatcher computes the
resume entry from (operation, gate kind, raising node). `should_skip` short-circuits
completed stages — answering a clarification re-runs ONLY the paused stage, never a
full-doc regeneration. No LangGraph checkpointer (M5 stands); the durable job row is the
single source of paused-state truth.

**One-sentence principle: resume never continues PAST a question — it re-runs the node
that owns the question, and every road re-passes Validate before anything permanent.**

## 10. Build list (sequenced)

**(a) Behavioral seam first (small, testable):**
1. Move agui_translator → `conversation_service/delivery/translator.py`; workflow pushes
   plain domain events through ONE `conversation_events` adapter (delete the runs/ twin).
2. Add `job.operation` enum + dispatcher routing (replaces intake + free-text folding).

**(b) Composer decomposition:**
3. Add `WorkflowAuthoringPlan.operations[]`, typed existing/local step refs, and
   one-operation adapters for current tools.
4. Build `MutationCompiler`: allocate IDs, apply to a candidate, rewrite local refs,
   derive affected steps, and guarantee no partial save.
5. Split the planner: Plan (shortlist+skeleton) and complete_steps (scoped mapping) as
   separate engine entries; MapParams literal fast-path from catalog schemas.
6. Add first-class replace/connect/compound operations and the fixed mapping ladder:
   direct ref → template/coalesce → explicit deterministic transform → explicit AI step → ask.
7. New nodes (LoadTemplate, Plan, Patch, MapParams, SaveDraft-move, Refine-move) +
   compose `graph.py`; Gate/Fail generalized into orchestration/primitives.
8. dependency_scan (`composer/scan.py`) — pure helper, used by Patch + tool preflight.
9. Idempotent-stage persistence (stage outputs on the job row) + should_skip wiring.
10. Register node names in `ORCHESTRATION_STEPS` + labels (FE stages appear automatically).

**(c) Mechanical renames last (pure moves, dedicated PR):**
11. `deployment/` → `orchestration/` + new slim `deployment/` (nodes + backends,
   absorbing provisioning/); composer unification (engine + nodes one home).
12. Guardrail updates (wiring manifests, import-linter) in the same PR.

**Verification:** per-step suite green; scenario tests for each matrix row; the worked
examples (create → add → update-param → remove-with-dependents → publish, and insert
analysis → remap Slack in one version) end-to-end; failed compound plans persist no
partial mutation; persisted documents contain no local step keys;
resume-after-clarification re-runs ONLY MapParams (assert plan/patch skipped); FE shows
per-stage progress without frontend changes.

## 11. Agent solidity — making the chat agent obey the resume rules

Principle: **the agent is never the enforcer.** An LLM following instructions is a
probability; a backend refusing a wrong move is a guarantee. Five layers; Layer 0 alone
is sufficient for safety — the rest make the agent *look* smart, not *be* safe:

- **L0 Backend enforcement (cannot break):** resume entry computed by the DISPATCHER
  from (operation, gate kind, raising node) — the agent never picks a resume point;
  publish pins the reviewed version hash server-side (stale → typed refusal); pending
  gate ⇒ conflicting tools return typed outcomes ("answer the open question first");
  gate answers require a claimed interaction_id. Worst case of agent confusion = an
  awkward relayed sentence, never a wrong action.
- **L1 State injection (knows the board):** add a pending-state block to the per-turn
  agent instructions (existing @agent.instructions mechanism): open gate text + id,
  pending operation, bound workflow + draft version. "done, connected it" then routes
  naturally.
- **L2 Narrow tools (safe levers):** NEW `continue_operation` tool with NO free-form
  args — backend resolves the pending op and enters at the correct node ("continue is
  not an intent"). All conflicting calls return structured Outcomes the agent relays —
  rules-as-data, not rules-as-prompt. EXTEND the existing deterministic gate-redirect
  (plain-code phrase handling while a gate is open, runs BEFORE the LLM) with
  world-gate phrases: "done/connected/continue" → fire revalidate directly (LLM not in
  the loop for the highest-stakes moves).
- **L3 Prompt + lie guard:** system-prompt creed (never claim success without a tool
  success; prefer answering the open question; publish only on explicit ask). KEEP and
  EXTEND the existing `_has_ungrounded_action_claim` guard (blocks "I've deployed…"
  with no tool call) to cover publish/add_step/remove_step claims.
- **L4 Behavior tests:** unit-test the structural guards (publish-while-gated refused;
  continue with nothing pending → honest reply; stale approve → re-preview); scenario-
  test the agent's ACTION SPACE (which tool fires given an injected pending-state
  context) using the scripted-engine harness that already drives the barge-in tests.

- **L5 Interaction cards (shrink the ambiguity surface):** cards take the highest-
  stakes answers OUT of free text — a clicked answer carries interaction_id + a typed
  value and maps deterministically to one gate (LLM not in the loop). World-gates:
  the connect card EMBEDS the real connect flow (status read from the integrations DB —
  the claim/reality gap barely exists). Approvals: the card shows the exact diff +
  version. Data gates: options as buttons → enum answers. Claim-check/Answered/TTL
  states already exist. Cheap upgrades: connect cards auto-resolve when integration
  status flips to connected; pin the one open card. Cards COMPLEMENT L0-L4 (users still
  sometimes type — that's what gate-redirect + context are for); L0 alone remains the
  safety guarantee.

One sentence: the backend is the law, the context is the map, the tools are the only
doors, the prompt is etiquette, the cards shrink the ambiguity surface, the tests are
the audit.

## 12. Out of scope

- LangGraph checkpointer adoption (documented V2 fallback only).
- Runtime/runs flow changes (separate plane).
- Conversation-layer items — tracked in `CHAT_ENGINE_HARDENING_PLAN.md`.
