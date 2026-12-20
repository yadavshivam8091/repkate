# Plan — Chat Engine Hardening (conversation_service + FE chat)

## DELIVERY STATUS (2026-07-18, branch `refactor/conversation-service`, uncommitted)

Backend, all verified (667 unit+arch tests green, ruff clean, changed-file mypy clean):
- ✅ **Phase 1** — `domain/outcomes.py` vocabulary, `tools/preflight.py`, `find_capabilities`
  tool, dead-code cleanup (`_DeferredEngine`, stale docs). 11 tests.
- ✅ **Phase 0.5** — deleted the dead NDJSON path (~250 lines: endpoints, `_CHAT_ROUTER`,
  stream methods, `ndjson_queue`, 5 event types); migrated 35 barge-in tests to the live
  submit path. Zero behavior change.
- ✅ **Phase 2/C1** — `InProcessConversationPushAdapter` (direct in-process delivery,
  kills the self-HTTP hop) + late-bound wiring + HTTP fallback. 3 tests.
- ✅ **Phase 2/C3** — stale-op sweep in the gate-reaper (`reap_stale_running`: a
  no-progress running/queued job → terminal `system_failure`, so the chat always gets an
  ending) + `stale_running_ttl_sec` config + repo query. 2 tests.
- ✅ **Phase 3 core** — structured `add_step` + `remove_step` tools: read draft →
  deterministic patch (tested `workflow_refiner` mutators) → build preview →
  `apply_workflow_edit_preview` verbatim-write rail (NO LLM recomposition) → fail-fast
  `Outcome` on bad target. 7 tests.

- ✅ **Phase 4 core (FE)** — spinner timeout (caps the eternal "typing…" when a submit
  acks but no frame arrives) + STATE_DELTA-without-base resync flag (no more silent
  drops; refetch wired). tsc + eslint clean. `repkate-web-platform`.
- ✅ **Phase 5 core** — `publish_workflow` tool (reuses the deploy rail; approval-gated)
  + `operations/suggestions.py` `suggestions_for(outcome)` (deterministic chips). 7 tests
  (674 total green).
- ✅ **Restructure (incremental)** — new clean subpackages grown (`domain/`,
  `operations/`) holding all new code; `retention_worker.py`→`retention.py`. Full
  60-file move deferred (below).

Deferred (with rationale — recorded so continuation is clean):
- **Phase 2 outbox (L1):** in-process persist (C1) + sweep (C3) close the eternal-spinner
  gap without cross-process retry infra; build only if a real surviving failure appears.
- **Phase 3 `update_step` param-edit:** the map.v1 param-construction is the one genuinely
  risky piece; param edits route through `refine_workflow` (LLM composer handles params).
- **Phase 3 `edit_workflow`→`refine_workflow` rename:** cosmetic, and `tool_name` is
  load-bearing in the HITL approval flow (11 refs); not worth the risk yet.
- **Phase 3 ledger L2:** separable table+migration+refactor.
- **Phase 4 (FE):** timing/lifecycle-sensitive (spinner-timeout, seal-on-disconnect,
  STATE_DELTA resync) — needs browser verification; `ui_context` + typed outcome cards
  need a BE frame-level `outcome` contract first. Do focused with the browser connected.
- **Phase 5** (`suggestions_for`, `publish_workflow`, control turns) and the **full
  restructure** — not started.

---


## Context

The chat assistant works mechanically but fails in confusing ways: unsupported asks
spend a minute "building" before failing mid-graph; job→chat results ride a
best-effort HTTP push that swallows failures (`conversation_push.py:45`) so a lost
push = eternal spinner; outcomes are fragmented so most failures render as
"Something went wrong"; every edit funnels through one free-text `edit_workflow`
that recomposes (risking unrelated nodes); the FE sends bare text so "update THIS
step" can't be resolved; and `conversation_service` is cluttered (root dumping
ground, 1047-line repository.py, 3 packages doing frames-out, engine split across
2 homes, stale "deferred LangGraph" docs, dead code).

Decisions locked with the user (2026-07-18): I implement everything (BE + FE);
restructure the tree FIRST; FULL operation ledger but built step-wise; approach
follows the user's Pipedream comparison doc
(`docs/operations/REPKATE_PIPEDREAM_COMPARIOSN.md`) — keep durable async
orchestration, add the missing spine: preflight, structured outcomes, guaranteed
endings, ui_context.

Repos: `repkate-platform-backend` (phases 0–3, 5) + `repkate-web-platform`
(phase 4). First execution step: commit this plan as
`repkate-platform-backend/docs/architecture/CHAT_ENGINE_HARDENING_PLAN.md`
(the Write was already drafted; it was interrupted by plan-mode switch).

## What we borrowed (and what we did NOT)

Three products solve three different halves; we take the front door from Pipedream,
the back half from Relay, and keep our durable spine (which neither has).

**From Pipedream** (the *front door* — discovery + honest fast answers):
- **Discovery-first tools:** `find_capabilities` before composing = their `search_tools`
  just-in-time pattern (over our curated DB catalog, not a thousand-connector long tail).
- **Tool returns a connection result, not a failure:** unconnected provider →
  `connection_required` card = their "MCP returns a connect URL, chat continues after
  auth" (we already do the stronger `connect_ref` version).
- **Only-patch-what-you-can-safely-modify:** structured `add/remove/update_step`
  patches + immutable versions = their String.com discipline (which refuses to AI-edit
  control-flow/Python/multi-trigger workflows). We never regenerate untouched nodes.
- **Clear separation** chat ↔ connectors ↔ accounts (their 3-surface split; ours is
  chat + Integrations page + connect gates).

**From Relay** (the *back half* — rich human-in-the-loop):
- **HITL as a first-class, assignable step type at runtime** — Relay's Approve/Reject,
  Data-input, Task-assignment steps with assignee, reminders, escalation, on-timeout
  policy. We take this as **V2 schema on the existing `UserInteraction`** (assignee,
  notification channel, reminder cadence, timeout behavior). Today our runtime gates
  are generic + account-scoped (anyone answers, nobody is *asked*) — Relay's ownership
  model is the gap to close later.
- **Typed step discipline** — every step is one typed action with a real schema
  (mirrors our capability catalog params JSON).

**From NEITHER (our differentiator, do not trade away):**
- Durable async orchestration + frame log + re-entry resume (Pipedream chat is ad-hoc;
  Relay is closed runtime) — the operation spine survives browser-close/crash/"return
  tomorrow".
- **Authoring-time conversational HITL** (approve this edit, connect mid-compose,
  clarify a field) — neither product has a real *building* conversation; Relay is
  builder-first, Pipedream chat is action-first.
- **Outcome-driven deterministic suggestions** — `suggestions_for(outcome)` chips;
  neither does contextual next-step suggestions in a conversation.

Net: the comparison *validates* this plan rather than changing it, and adds exactly one
V2 backlog item (Relay-style gate ownership/escalation), already listed in Out of scope.

## Principles (simplicity contract)

- No new frameworks/infra/engine swap — everything rides existing catalog,
  versions, gates, frame log, SSE.
- One folder = one job. ONE vocabulary file (`domain/outcomes.py`).
- Additive migrations: new tools beside old; old becomes fallback.
- One small PR per phase; guardrails (openapi golden, wiring manifests,
  import-linter) updated in the same PR.
- Expected failures are outcomes, not exceptions. SSE is delivery only.
- Nothing pending lives in the LLM's memory — "continue"/answers resume
  persisted pending state.

## Target architecture (5 layers)

```
① INPUT ADAPTERS   text · template (exists) · voice/video later (same commands)
② CONVERSATION     Pydantic AI agent → exactly ONE tool per message
   queries:  find_capabilities(NEW) · list_workflows · list_runs
   mutations: create_workflow · add/remove/update_step(NEW) · publish_workflow(NEW) ·
              refine_workflow(=old edit_workflow, fallback) · run/pause/activate/submit_input
   HITL-A: approval-required tools pause turn (deferred tools — exists)
③ OPERATION SPINE  sync preflight(NEW) · outcome union(NEW) · operation ledger
                   (NEW, step-wise) · guaranteed final message(FIX) · suggestions_for(NEW)
④ DURABLE AUTHORING intake→compose→validate→save · immutable versions ·
                   HITL-B gates (interrupt→UserInteraction, re-entry) — exists
⑤ RUNTIME          exists (V2: gate assignee/escalation)
SHARED: capability catalog feeds ② discovery, ③ preflight, ④ shortlist.
```

~26 conversational intents all flow the same 6 steps: persist → resolve one tool
→ preflight → work → validate+version → guaranteed ending. Multi-ask = agent
decomposes into sequential single commands; stop-and-report on mid-chain failure.

## Contracts

**Outcome union** — `conversation_service/domain/outcomes.py`:
`OutcomeType = draft_ready | clarification_required | connection_required |
capability_unavailable | validation_failed | system_failure`;
`Outcome{type, message, details}`. Every mutation tool returns it; AG-UI translator
carries it as an additive `outcome` field on existing CUSTOM/assistant_notice
frames (wire compatible; FE falls back to text if absent).

**ui_context** (FE submit payload, all optional):
`{workflow_id, draft_version_id, selected_node_id, active_panel}`.

**Tools:**
- `find_capabilities(query, limit=8) -> {matches:[{ref,label,available,connected,connection_type}], none_reason?}`
- `apply_authoring_plan(base_version_id, operations[]) -> Outcome` — canonical mutation
  entry; one-operation tools below normalize into this contract
- `add_step(after_node_id|before_node_id, capability_ref, inputs?) -> Outcome`
- `replace_step(node_id, capability_ref, inputs?) -> Outcome` — preserves node ID and
  position; validates affected downstream mappings
- `remove_step(node_id, strategy: rewire|remove_dependents|null) -> Outcome`
- `update_step(node_id, changes) -> Outcome` — approval-required (HITL-A)
- `refine_workflow(instruction) -> Outcome` — renamed edit_workflow, fallback
- `publish_workflow(expected_version_id) -> Outcome` — publish preflight (draft
  still current? validated? connections ready?); blockers map onto existing
  outcome types (connection_required / validation_failed); publishes the EXACT
  reviewed version — if a newer draft exists, return blocked, never auto-deploy.
  Rides the existing deploy action API. Approval-required (HITL-A).
- All mutations call `tools/preflight.py` first (capability available? connection
  type supported? target resolvable via ui_context? base version current?).
  Preflight failure ⇒ immediate Outcome, NO job. Step tools apply validated patch
  → new immutable version via existing versioning/diff; never recompose untouched nodes.

**Modality-readiness rule (makes voice/video cheap later):** tool handlers are
thin wrappers over programmatically-callable command functions — an input adapter
(video extraction, voice STT) can emit `[create_workflow, add_step, …]` as data
and run them through the SAME preflight/outcome path with no LLM in the middle;
extracted commands surface as normal approval cards before applying. Submit's
`input_type` stays extensible (text|compose|template|voice|video later).
Acceptance criterion: a new modality = one input adapter + (for video) one
extraction capability; ZERO changes in layers ②–⑤.

**HITL routing rule (A vs B):**
```
approve edit/publish (preview)         → A (deferred tool, in-turn)
quick single-field clarification       → A (agent asks, retries tool)
connect an account (connect_ref)       → B (durable — may take days)
OTP / mid-run input                    → B (durable + short TTL)
clarify inside a running durable job   → B (job already awaiting_input)
```

**Idempotency:** one atomic plan per user message; the operation record (L2) keys on
`user_message_id`, making duplicate submits naturally idempotent. A plan may contain
multiple ordered mutations but produces one candidate and at most one new workflow
version. `publish_workflow` additionally pins `expected_version_id`.

**Operation ledger (FULL, step-wise):**
- L1 (Phase 2): outbox-style retry on job→conversation push + `delivered_message_id`
  flag — no command ends without its final message landing exactly once.
- L2 (Phase 3): `conversation_operation` table {id, session_id, user_message_id,
  command, status(received|preflight|running|waiting_for_user|validating|completed|
  blocked|failed), outcome_json, final_message_id, timestamps} — unifies today's
  scattered fragments (active_run_id, related_run_id, pending_action_json,
  UserInteraction).
- L3 (Phase 5): `GET /…/operations/{id}` + FE reconciles progress cards on
  reconnect (spinner resolves to done/failed/running).

**Suggestions:** `operations/suggestions.py::suggestions_for(outcome, readiness,
workflow_state)` — deterministic chips per outcome, emitted via existing
CUSTOM{suggestions}; FE chips unchanged.

## Long-job live status (stays connected; flow cleaned)

Long jobs remain LIVE exactly as today: RUN_/STEP_ frames stream over SSE into the
progress card while the job runs. Three flow cleanups (verified against current code):

- **C1 — kill the self-HTTP hop.** Today every progress tick does
  `httpx.AsyncClient(...).post("/internal/conversations/push")` — the monolith
  HTTP-calling ITSELF per frame, new client each tick, 5s timeout, failure swallowed
  (`deployment/adapters/conversation_push.py`). Fix: in-process callers (workflow
  orchestration) call the conversation ingress **port directly** (DI, like every other
  cross-module adapter) so frame persistence can share the caller's transaction/outbox.
  The HTTP `/internal/conversations/push` door REMAINS — but only for genuinely
  external callers (the sandbox runtime container). → Phase 2 (this is half of the
  guaranteed-ending fix; same-process = same-transaction).
- **C2 — progress frames carry `operation_id` + `stage` explicitly.** Today the FE
  infers stages from step labels against a hardcoded stage list. Additive frame
  fields; the card keys on the shared stage enum instead of label matching.
  → emission in Phase 2, FE consumption in Phase 4 item 2/6.
- **C3 — silent-death sweep.** A job that hard-crashes without emitting a terminal
  event leaves the card at "3 of 4" forever. Fold a stale-operation check into the
  EXISTING gate_reaper loop (no new worker thread): running operation with no
  event/heartbeat past timeout → `system_failure` outcome → final message via the
  bridge. → Phase 2.

## Code-flow rules (clean in code, not just structure)

Enforced in review on every phase:

1. **Every mutation tool is the same shape, readable top-to-bottom:**
   ```
   check = preflight(...)          → early return Outcome if it fails
   patch = build_...(...)          → pure function, no I/O
   missing = required_fields(...)  → early return clarification_required
   version = apply_and_save(...)   → the ONE write
   return draft_ready(version)     → one exit type, always
   ```
   Max nesting depth in any tool: one. No `if/if/if` pyramids.
2. **Outcomes are return values, never exceptions.** `raise` = actual bugs only;
   `-> Outcome` in the signature tells you everything a function can do to you.
3. **One write per flow.** Everything before the write is pure reads/functions;
   if the write didn't happen, nothing happened.
4. **Data flows one way, no cycles:** tool → job → events → translator → frame log
   → SSE → FE reducer. The job never reads from chat; chat never reaches into the
   job. One serialization point stamps seq (exists — keep).
5. **Resume = re-entry** (exists — keep): a paused job resumes by re-running with
   (current version + answer) as plain inputs. No suspended coroutines, no
   checkpoint state to corrupt.
6. **Traceable by grep:** one message = one `operation_id`, stamped on the tool
   call, job, every frame, and the final message.

## Phase 0 — restructure conversation_service (moves only, zero behavior change)

```
conversation_service/
├── module.py · constants.py · exceptions.py · ports.py (absorbs tools/ports.py)
├── api/         router.py · internal.py (split from router) · schemas.py (← root)
├── domain/      models.py (← root) · outcomes.py (NEW, Phase 1)
│   └── repositories/  sessions.py · messages.py(frames) · interactions.py  (split repository.py 1047L)
├── agent/       engine.py (← chat_engine/pydantic_ai_engine) · fallback.py
│                (← fallback_engine + capabilities.py keyword router) ·
│                prompts/(+loader) · core/ (← chat_engine/agent/*) · testing/fake_engine.py
├── tools/       registry.py · preflight.py (NEW, Phase 1) · handlers/ · clients/
├── operations/  NEW pkg (filled Phases 2/3/5: bridge.py · models.py · service.py · suggestions.py)
├── turns/       service.py (← application/generation/turns.py, split submit vs drive) ·
│                queue.py · emitter.py
├── sessions/    sessions.py · messages.py · interactions.py (← application/*_service.py)
├── delivery/    sse.py · publisher.py(+relay) · ingress.py · progress.py ·
│                builders.py (← presentation/*)   [merges push/ + stream/ + presentation/]
└── retention.py (← retention_worker.py)
```

Also: delete dead `_DeferredEngine` (module.py:48) + unmounted `_CHAT_ROUTER`
(api/router.py:119,139); fix stale "deferred (LangGraph)" docstrings. Update
`tests/architecture/` wiring/workers manifests + import-linter; openapi golden
must stay byte-identical (paths don't move).

## Code-level simplifications (verified by deep-dive; folded into phases below)

**Dead code — VERIFIED 2026-07-18 (baseline: 645 unit+arch tests green):**
- `_DeferredEngine` (module.py:48) — ZERO uses. Delete now (trivial). ✅ clean
- Stale "deferred LangGraph" docstrings — fix now. ✅ clean
- **NDJSON path — NOT purely dead, DEFERRED.** `_CHAT_ROUTER` is unmounted and no FE
  client calls `/sessions/{id}/stream` ✅ — BUT `test_conversation_text_delta_bargein.py`
  drives its barge-in/text-delta coverage THROUGH `service.stream_turn` as the test
  harness. Deleting the ~200 lines requires first migrating those tests to the submit
  path. NOTE: `engine.stream_turn(context)` (the live frame producer) is a DIFFERENT
  method and stays. → dedicated follow-up "Phase 0.5" (migrate bargein tests → submit,
  then delete NDJSON), not Phase 0.
- **`active_run_class` — write-only DEFERRED to Phase 1.** Confirmed no reader (only
  assignments in repository.py + test fixtures). Drop column + `_run_class` + 4 test
  fixture lines together with a migration in Phase 1.

**Restructure blast radius (measured):** only `main.py` imports the module externally
(imports `ConversationServiceModule` only). But **15 test files deep-import internals**
(chat_engine.*, presentation, push.publisher, tools.*, models, ports, schemas) — those
imports are the churn a full move rewrites.

**Refactors, assigned to the phase already touching that file:**
| Item | What | Phase |
|---|---|---|
| turns.py `_submit_message_turn` (238-352) | 8-branch admission logic → routing enum + ONE dispatch; kills 6× repeated `_enqueue_turn` kwarg bundle | 3 |
| turns.py stale-recovery duplicated 2× | extract `_recover_stale_if_needed` | 3 |
| turns.py two supersede methods share tail | merge, param = old ids | 3 |
| turns.py `_maybe_handle_gate_redirect` (697-821) | 5 unrelated gate flows in one body → per-kind handlers | 3 |
| emitter.py `_consume_engine` | split streaming vs batch engines | 2 |
| emitter.py 4× `_emit_tool_*` + 2× suggestions emitters | table-drive / merge | 2 |
| emitter.py reasoning 4-field sub-state | one `_ReasoningBlock` dataclass (None=closed) | 2 |
| repository.py supersede inlines seal+begin (577-698) | compose `_seal_locked` + `_begin_locked` | 3 |
| repository.py claim-guard duplicated 4× | extract `_matching_claim` | 3 |
| interaction_service.py answer-tail duplicated 4× | extract `_record_answer_and_snapshot` | 5 |
| results.py `_deferred_result` 90-line edit-preview blob | extract `_prepare_edit_workflow_change` | 1 |
| 4 inconsistent degradation paths | one `degraded_result(context, message, code)` — pairs naturally with the outcome union | 1 |
| service.py ~15 private test-only forwarders + logger monkeypatch (62-66) | delete once tests target sub-services | 5 |
| `_drive_generation` broad catch (476) re-runs engine mid-seal | audit for double-emit | 2 |

**Document, do NOT restructure (load-bearing):** the five-field generation state
machine (in-memory active map + durable lease + queued_turns + pending_action_json
+ active_run_id) — write the ownership/transition table into the module docstring
(Phase 0); `prune_frames` snapshot-floor logic; publisher InMemory/Redis duo;
relay_pusher indirection; claim staleness logic.

## Phases

| Phase | Scope | Repo | Size |
|---|---|---|---|
| 0 | Restructure tree · delete dead code (incl. NDJSON path ~200 lines) · fix stale docs · write state-machine ownership table | BE | M |
| 1 | outcomes.py + preflight.py + find_capabilities tool + wire outcomes through existing tools | BE | M |
| 2 | Guaranteed ending: in-process push → direct port call (C1, kills self-HTTP) + outbox/retry + delivered_message_id (ledger L1) · operation_id+stage on progress frames (C2 emission) · stale-op sweep in existing reaper (C3) | BE | M |
| 3 | add/remove/update_step patch tools (+approval on update); edit_workflow→refine_workflow fallback; ledger L2 table | BE | M-L |
| 4 | FE: ui_context on submit · outcome cards (capability_unavailable + validation_failed variants) · spinner timeout (~20s) · seal half-streamed bubble on disconnect · STATE_DELTA-without-base → one-shot refetch · CUSTOM{open_panel}/{progress} handlers · TTL-gate deactivation on RUN_CANCELLED{hitl_ttl_expired} | FE | M |
| 5 | suggestions_for(outcome) · publish_workflow tool · control turns (continue/cancel/undo-via-version-revert/correction) · multi-ask sequencing · ledger L3 GET + FE reconcile | BE+FE | M |

Order: 0 → 1 → 2 → 3 → 5; Phase 4 starts after Phase 1's outcomes.py lands
(FE items 1–5 and 7 need no ledger; FE item 6 waits for L3).

**Phase 4 FE items (numbered):**
1. `ui_context` on submit (+ selected-node plumb from graph panel) — S
2. Outcome cards: capability_unavailable + validation_failed variants (reuse card components) — M
3. Spinner timeout ~20s → "still working…/retry" — S
4. Seal half-streamed bubble on stream disconnect — S
5. STATE_DELTA with no base snapshot → one-shot workflow refetch (fix silent drop) — S
6. Reconnect/reload reconciliation via operations GET (needs ledger L3); progress
   card keys on frame `operation_id`+`stage` enum instead of step-label inference — S
7. CUSTOM{open_panel}/{progress} handlers + deactivate expired gate cards on
   RUN_CANCELLED{hitl_ttl_expired} — S

## Key existing code to reuse (verified current)

- Tool registry: `conversation_service/tools/registry.py` (TOOL_SPECS, 8 tools).
- Catalog + availability: `workflow_service/catalog/capabilities/` (service.py
  `available` flag, `assess_connections`); composer shortlist gap detection
  `composer/planner.py:90-93, 251-262`.
- Versioning/diff: WorkflowDraftAdapter immutable versions + content_sha256 +
  server-side make_patch (state_sync).
- HITL: Pydantic AI DeferredToolRequests (Layer A, `pending_action_json`);
  `ctx.interrupt()` → UserInteraction → continue re-entry (Layer B).
- Push path to fix: `deployment/adapters/conversation_push.py` →
  `POST /internal/conversations/push` → `stream/ingress.py`.
- Action APIs: POST /workflows, /{id}/edit, /{id}/continue, DELETE (definition/router.py).
- FE: `features/conversation/stream/use-chat-stream.ts` (submit payload at
  `lib/api/conversations.ts:98-132`), `chat-reducer.ts` seq-dedupe, gen-id fence,
  `handlers/state-delta.ts:11` (silent-drop to fix), `custom.ts` (add open_panel/
  progress branches), `interaction-card.tsx` (variants for new outcome cards).

> **NOTE:** the composer/graph restructure below has been finalized and extracted into
> its own plan: `docs/architecture/COMPOSER_HARDENING_PLAN.md` (module tree, BOTH full
> node-level graphs incl. LoadTemplate/revalidate entries, the complete node inventory,
> all-12-case path table, resume semantics, sequenced build list). That doc is the
> authority for the composer work; the sections below remain as design history.

## Workflow-service restructure v2 — FINAL tree (2026-07-18, supersedes v1 below)

User's rule: **one submodule = one job.** v1 wrongly left flow-owned nodes (clarify,
save_draft, complete) in orchestration/ and kept orchestration/deployment fuzzy.
Corrections:
- **Two business FLOWS, each owning its WHOLE graph:** composer/ (build/edit a draft)
  and deployment/ (take a draft live + the infra backends: docker/k8s — absorbs
  provisioning/). **orchestration/ = the MACHINE only** (runner wrapper, state/context/
  base, flow-agnostic Gate/Fail primitives, dispatcher+workers+reaper+progress,
  adapters). Zero business nodes in orchestration.
- **intake node DELETED** — it was only routing; the dispatcher picks which graph to
  run off job.operation.
- Node homes: compose/refine/clarify/save_draft (+ new plan/patch/map_params) →
  composer/nodes · validate → validation/ (the one shared station) · provision/
  schedule/promote(=complete) → deployment/nodes · awaiting_input/fail →
  orchestration/primitives (generic pause/fail machinery).

```
workflow_service/
├── definition/     schemas · models · repos · WorkflowApiService
├── catalog/        capabilities
├── composer/       FLOW #1 — graph.py · nodes/(plan,patch,map_params,refine,clarify,
│                   save_draft) · engine/(planner,prompts,deterministic) · mutators.py ·
│                   edits/(edit_validation,change_preview) · ports.py
├── validation/     SHARED station — mapping validator · readiness · ValidateNode
├── deployment/     FLOW #2 — graph.py · nodes/(provision,schedule,promote) ·
│                   backends/(docker,kubernetes,…)  ← absorbs provisioning/
├── orchestration/  MACHINE — runner.py · state/context/base · primitives/(Gate,Fail) ·
│                   jobs/(dispatcher,workers,gate_reaper,progress) · adapters/(drafts,
│                   billing,scheduler,notifications,interactions,conversation_events)
└── runs/           deployed-workflow execution (separate)

dispatcher routes job.operation → compose graph | deploy graph; both graphs share
validation/ValidateNode + orchestration Gate primitive; resume re-enters the OWNING
graph only.
```

**COMPOSE GRAPH (composer/graph.py) — node-level:**
```
dispatcher ─ op ─┬ create      → plan(LLM skeleton, persisted) ─┐
                 ├ add/rm/move → patch(no LLM) ─ dependency_scan┤
                 │                └ broken refs → GATE(rewire?) │
                 ├ update-params ───────────────────────────────┤
                 └ refine(cross-cut, whole-doc LLM) ──────┐     │
                                                          │     ▼
                                              map_params(scoped complete_step;
                                              create loops per step; literal
                                              missing → GATE "which channel?")
                                                          │
                                                          ▼
                                    validate(SHARED) ─ ready → save_draft → END
                                          └ not ready → GATE(connect_ref) → END(paused)
any error → FAIL → END. Resume re-enters THIS graph; persisted stages (plan/patch) SKIP.
```

**DEPLOY GRAPH (deployment/graph.py) — node-level:**
```
dispatcher(op=deploy) → validate(SHARED) ─ ready → provision(backends/docker·k8s)
                             └ not ready → GATE(connect_ref/blockers) → END(paused)
provision ─ has scheduler? → schedule → promote(EXACT reviewed version → live) → END ✓
          └ no scheduler  ────────────► promote → END ✓
any error → FAIL → END.
```

## Workflow-service restructure — refined top-level tree (2026-07-18, v1 — superseded)

User critiques, all confirmed correct:
1. **`deployment/` is misnamed** — it holds the whole authoring line (intake/compose/
   refine/clarify/workers/translator), of which deploy is ONE command. → rename to
   `orchestration/`; only provision/schedule/promote stay deploy-named.
2. **agui_translator belongs to conversation_service** — AG-UI is the conversation's
   wire language. Flip ownership: workflow pushes PLAIN DOMAIN EVENTS through the port;
   conversation `delivery/translator.py` translates → frames beside ingress/persist/SSE.
   This also kills the duplication: TWO identical ConversationPushAdapter twins
   (deployment/adapters + runs/adapters) collapse into ONE domain-events adapter.
3. **Orchestration is its own flow** — the line (runner/routing/workers/jobs) is
   separate from the stations; composer/validation/deployment CONTRIBUTE nodes to it.
4. **Validation is shared** between compose and deploy → stays its own module and
   GAINS ValidateNode (both paths route through the one check station).

Target tree:
```
workflow_service/
├── definition/     schemas · models · repositories · WorkflowApiService (unchanged)
├── catalog/        capabilities (unchanged)
├── composer/       ONE home (ends the composer/ vs deployment/composer split):
│   ├── engine/     planner(LLM) · prompts · deterministic
│   ├── mutators.py (workflow_refiner surgical ops)
│   ├── edits/      edit_validation · change_preview   (edit semantics = composer domain)
│   ├── nodes/      PlanNode · PatchNode · MapParamsNode(complete_step) · RefineNode
│   └── ports.py    ComposerPort: compose · refine · complete_step
├── validation/     mapping validator · readiness · ValidateNode (shared station)
├── orchestration/  ← renamed from deployment: graph/(runner,state,context,base) ·
│                   nodes/(intake,clarify,awaiting_input,save_draft,complete,fail) ·
│                   jobs/(orchestrator,workers,progress) · adapters/(drafts,billing,
│                   scheduler,notifications,interactions,conversation_events — ONE)
├── deployment/     ONLY deploy-specific: ProvisionNode · ScheduleNode · provisioning
│                   glue · promote-to-live
└── runs/           deployed-workflow execution (separate flow; its push-adapter twin
                    deleted, uses the shared domain-events adapter)

conversation_service/delivery/   ingress · translator.py (agui_translator moves here)
                                 · sse · publisher
```

Sequencing: (a) BEHAVIORAL seam first — translator into conversation ingress + one
domain-events push port (small, testable); (b) MECHANICAL renames second —
deployment→orchestration + composer unification (pure moves, the dedicated restructure
PR, now expanded to the workflow side). (a) before (b) so renames move clean code.

## Composer-as-graph-nodes (2026-07-18, ground-truth findings — supersedes the
## "complete_step as a port method" shape below; the case matrix itself stands)

**Findings (verified in code):**
- The orchestration graph IS LangGraph already: `deployment/graph/runner.py` builds a
  `StateGraph(OrchestrationState)` with conditional-edge routing tables; nodes are
  engine-agnostic `BaseOrchestrationNode`s; compiled WITHOUT a checkpointer (M5 rejected
  the checkpointer, not LangGraph). `langgraph>=1.2` + `langgraph-checkpoint-postgres`
  (installed, unused) in deps.
- HITL = `ctx.interrupt()` (custom, generic kinds) → job awaiting_input + UserInteraction
  → resume RE-ENTERS from `intake`; completed stages skip via `should_skip` + state on
  the job row. ANY node can interrupt (today only Clarify/AwaitingInput do).
- The composer is the ONLY non-node part: `ComposeNode` = one opaque
  `await composer.compose()` hiding shortlist → agent → output-validator/ModelRetry.
  No per-stage progress; pause only by RETURNING ClarificationRequest.
- **Hidden cost today:** clarification resume re-runs the ENTIRE compose (fresh full-doc
  LLM call) — expensive + drift risk in steps the user never mentioned.
- Per-node FE progress is automatic once node names are registered in
  `progress/step_emit.py` `ORCHESTRATION_STEPS` + labels; the AG-UI translator is generic.
- Routing already branches per command (edit→RefineNode, deploy skips compose); add/
  remove/modify are NOT first-class — folded into one "edit" command + free text.

**Decision: Option A — decompose the composer into nodes of the existing graph.**
(B = LangGraph checkpointer kept as documented V2 fallback only — it re-opens M5 by
creating a second source of paused-state truth beside the job row. C = new engine: no.)

Target graph:
```
intake ── routes on job.operation (NEW first-class enum, replaces free-text folding)
  ├─ create      → plan(skeleton, shortlist) → map_params(loop per step)
  ├─ authoring_plan → mutation_compiler → patch(deterministic mutators)
  │                                      → map_params(affected steps only)
  ├─ add/remove/move/update      → normalize to one-operation authoring_plan
  ├─ refine (cross-cutting)      → refine (whole-doc, case 11 only)
  └─ deploy                      → validate → provision → …
all paths → validate → save_draft / awaiting_input / clarify
ANY node may ctx.interrupt; resume re-enters, completed stages SKIP because each
stage persists its output on the job row (idempotent-stage rule).
```
- `complete_steps` becomes the INSIDE of `map_params` (a node, not a port bolt-on);
  scoped-diff guard = existing unrelated-steps check as ModelRetry constraint.
- Fixes the resume cost: plan output persisted → answering a clarification re-runs
  ONLY mapping, never full-doc regeneration.
- Build list: split planner into plan/map stages · `operation` enum on the job +
  `_after_intake` routing entries · new node classes registered in `runner._nodes` ·
  names+labels in `ORCHESTRATION_STEPS` · idempotent-stage persistence · dependency_scan
  (unchanged from matrix below).

## Composer restructure — the full edit case matrix (2026-07-18, supersedes the
## "params route to refine" deferral)

User-identified gap: the composer does TWO jobs — (a) generate steps, (b) MAP data
between nodes (map.v1 `{$ref}` wiring). The shipped `add_step` handles only structure:
it appends (no in-between insertion) with empty params — a step consuming upstream
output lands disconnected (validation fails honestly, but that's not correct behavior).
`remove_step` likewise leaves dangling downstream `$refs` for the validator to reject
instead of resolving them.

**Rule that falls out of the case matrix: structure and ID rewriting are deterministic;
mapping intent may use the composer but remains scoped to compiler-derived affected steps,
never the whole document. Transformations are explicit workflow steps.**

Case matrix (P=deterministic patcher · Cs=scoped composer · C=full composer):
1 create → C · 2 add self-contained step (any position) → P (+clarify literals) ·
3 add step consuming upstream output → P then Cs · 4 remove no-dependents → P ✅ ·
5 remove with dependents → P + ask (rewire/remove-both/cancel), rewire = Cs ·
6 update literal param → P (catalog schema-driven) · 7 remap/swap capability → Cs ·
8 move step → P + V, Cs if refs break · 9 rename → P ✅ · 10 connect steps → Cs ·
11 cross-cutting refine → C ✅ · 12 schedule/inputs → P ·
13 compound insert/replace/remap → one atomic plan, P then Cs(affected set) ·
14 incompatible deterministic shape → insert `transform.jsonata@v1`, then Cs.

**Restructure:**
- `ComposerPort` gains a scoped mapping op:
  `complete_steps(doc, affected_step_ids, plan) -> minimal patch`
  — fill ONLY the compiler-derived affected steps' map.v1 params, given the frozen
  doc + upstream steps' declared outputs. Guarded by the EXISTING unrelated-steps check
  (`validate_edit_preview`) as a ModelRetry constraint, not post-hoc rejection.
- New pure `MutationCompiler(plan, base_doc) -> candidate + id_map + affected_step_ids`:
  allocate permanent IDs for plan-local keys, apply ordered operations, rewrite refs, and
  return no candidate on failure. Local keys never reach persisted workflow JSON.
- New pure helper `dependency_scan(doc, target_id) -> {needs_inputs, broken_refs}` —
  makes tool routing decidable without an LLM.
- Fix `add_step` placement: support before/after anchor insertion (intent already
  models it), not just append.
- Tools route: P alone when scan is clean; P→Cs when inputs needed / refs break;
  clarification gate on remove-with-dependents. Preview/approval/verbatim-save rail,
  outcomes, suggestions all unchanged downstream.
- `refine` demotes to case 11 (genuinely cross-cutting) only.

## Phase 3 design (mapped 2026-07-18 — "moderate reuse", build order)

Verdict from exploration: almost every building block exists; the composer's whole-doc
LLM regeneration is entirely avoidable via a verbatim-write rail.

**Reuse (do NOT rebuild):**
- Node-mutation primitives: `composer/workflow_refiner.py` (`_append_step`/`_remove_step`/
  `_rename_step`/`_step_from_description`) — pure-Python step-list mutators; only their
  regex free-text front-end is throwaway.
- Typed single-op intent: `definition/schemas/edit_intent.py` `WorkflowEditIntent`
  remains reusable as a compatibility adapter. The target canonical contract is
  `WorkflowAuthoringPlan.operations[]` with discriminated operation and step-ref types.
- "Did only what was asked" validation: `deployment/edit_validation.py`
  `validate_edit_preview` (+ `_validate_add_step`/`_validate_remove_step`/`_validate_modify_step`).
- Structural/catalog validation on an arbitrary doc: `validation/mapping.py`
  `WorkflowMappingValidator.validate` / `catalog/service.py` `validate_workflow`.
- No-LLM verbatim-write rail: `apply_workflow_edit_preview` → `RefineNode` writes
  `preview.workflow_json` directly (composer/node.py:137-145) — reuses versioning, lock,
  events, session-push for free.
- Read current draft: `WorkflowClient.get_workflow` already returns
  `workflowJson`+`activeVersionId`+`draftVersionId` (in-process via `Services.workflow_api`).

**Schema note:** `WorkflowJson` is a LINEAR `steps: list[WorkflowStep]` (order = list
index), NOT a node/edge graph. Branching via `when`/`routes`. Params are `map.v1`
objects (`{$ref}`/`{$template,vars}`), NOT `{{...}}` strings — constructing valid
map.v1 params for add/update is the one genuinely new/risky piece.

**Build order (each safe/additive; structured tools land BESIDE refine, which stays):**
1. `remove_step` (simplest — drops a step, no param construction): read draft →
   deterministic patch → validate (catalog+intent) sync → fail-fast Outcome if invalid →
   else build preview + `apply_workflow_edit_preview` (async verbatim write, draft_ready
   frame flows back via Phase-2 delivery). Dependents → validation_failed (rewire strategy later).
2. `update_step` (change one node's params) + `add_step` (construct a new step) — same
   rail, plus map.v1 param construction from the catalog's input schema for the ref.
3. Rename `edit_workflow` → `refine_workflow` (fallback). **CAUTION:** `tool_name` is
   load-bearing in `pending_action_json` + approvals keying (HITL approve/deny) — 11
   refs across 4 test files; do this carefully with the approval flow, or keep the
   internal name and only change the user-facing label.
4. Ledger L2 (`conversation_operation` table) + turns/repository refactors — separate.

## Out of scope

Voice/video adapters (design ready — they emit the same commands); Pipedream MCP
long-tail connectors; Relay-style gate assignee/reminder/escalation (V2);
custom-agent capability; replacing FE reducer with @ag-ui/client.

## Verification

- Per phase: `ruff` + `mypy` + full unit suite green; guardrail tests updated;
  Phase 0 reviewed as moves-only diff with byte-identical openapi golden.
- Phase 1: unit test — unavailable capability → instant capability_unavailable
  outcome, NO orchestration job created; "do you support X?" answered without composing.
- Phase 2: test kills push mid-flight → final message still lands exactly once
  (idempotent via delivered_message_id); in-process publish is a direct port call
  (no httpx to self — assert no HTTP in that path); crashed job with no terminal
  event → sweep produces system_failure final message after timeout.
- Phase 3: version-diff assert — patch touches only target node; dependent-step
  delete → clarification outcome with rewire/remove options.
- Phase 4: tsc/eslint clean + live browser pass per flow (create→add→update→delete
  worked example end-to-end in build session).
- Phase 5: scenario test for the full worked example + "continue with nothing
  pending" answers honestly; publish with a stale expected_version_id → blocked
  outcome, never deploys; commands invoked programmatically (no agent) flow the
  same preflight/outcome path (modality-readiness proof).
