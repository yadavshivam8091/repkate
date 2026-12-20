# Streaming Contract — Live Workflow Experience (backend half)

> **Status: LOCKED (V1 design).** Backend counterpart to the web platform's `docs/FRONTEND_SDK.md`.
> This is the single source of truth for the **event stream + `workflow_json` shared state**
> that the frontend SDK consumes. Derived from a multi-agent research + adversarial-review pass
> (Claude/Artifacts, Vercel AI SDK, LangGraph, AG-UI/CopilotKit, Replit/Lovable/Bolt/v0, Cursor/Devin).

---

## TL;DR
The orchestration engine is the **single writer** of a durable, ordered event log + a shared
`workflow_json` state document. A thin gateway projects that log over **one SSE stream per chat
session** (replayable via `Last-Event-ID`). The wire vocabulary is **AG-UI** (`RUN_/STEP_/
TEXT_MESSAGE_/TOOL_CALL_/STATE_SNAPSHOT/STATE_DELTA/CUSTOM`) so chat, build progress, runner
execution, and human-in-the-loop all ride **one self-describing format** and the FE never
special-cases a workflow. We **reuse ~80% of this from the deferred `conversation_service`** —
this is rename-and-unify, not a rebuild.

---

## Why this shape (the convergent standard)
Every reference system (Claude Artifacts/Code, Vercel AI SDK, LangGraph, Cursor/Devin, Replit/
Lovable/Bolt/v0) converges on:
- **One typed event stream over SSE** + `Last-Event-ID` resume + **one shared state document**; every view is a projection.
- **AG-UI** as the emerging event taxonomy (the FE SDK already specifies `STATE_SNAPSHOT` + RFC-6902 `STATE_DELTA` and Vercel `useChat` parts). Clients ignore unknown event types / unknown `CUSTOM.name` for forward-compat.
- **Session = thread, job/turn = run.**
- **Side panel is backend-decided** (Artifacts/Canvas trained-trigger precision), not a FE heuristic; content **streams into** the panel.
- **HITL = durable pause/resume** (engine-agnostic `interrupt()` helper → `awaiting_input`; a `continue` command resumes): pause → render a generative-UI form → answer → re-run `intake→validate` with the answer applied. Durable via the **job row in Postgres** (no engine checkpoint), so it's Temporal-portable + single-source-of-truth.
- **Coarse step/tool events** for progress; **token deltas only for the assistant's chat reply** (a queue-driven node graph emits steps, not tokens).

## Reuse-first (what already exists)
`conversation_service` (currently deferred) already ships: a parts-based `Message`; **SSE +
Last-Event-ID + Redis fanout**; a `Session` model with `control_plane`/`workflow` scopes +
partial-unique indexes; durable `UserInteraction` gates mirrored to `Session.pending_action_json`;
a **submit→continue** resume path; and the orchestrator already fans an orchestration `part` to
push keyed by `job.session_id` + `ref_id`. **Plan: un-defer only the sessions/SSE/submit slice;
keep its LangGraph chat engine deferred.**

---

## Standards & libraries (no bespoke vocabulary)
The one anti-pattern we explicitly kill is **inventing event vocabularies**. We had two ad-hoc ones (conversation `parts` + orchestration `{step}_started` strings); we collapse to **one standard wire schema (AG-UI)** and adopt off-the-shelf OSS for the plumbing — we never hand-roll a standard.

| Concern | Library / standard | Note |
|---|---|---|
| Event schema | **AG-UI** (use its types; extend `BaseEvent` with our envelope keys) | the standard the FE SDK consumes; `CUSTOM` is the sanctioned extension point |
| SSE transport | **`sse-starlette`** (`EventSourceResponse`) | `Last-Event-ID`, heartbeats, retry — never hand-roll SSE framing |
| State deltas | **`python-json-patch`** (server, BSD) / **`rfc6902`** chbrown (FE, MIT, actively maintained) | RFC-6902; never hand-roll. ⚠️ **NOT `fast-json-patch`** — dormant since 2022 + prototype-pollution CVE history. Harden the apply path against `__proto__`/`constructor`/`prototype` regardless of lib. |
| HITL pause/resume | **Command-driven re-entry** (durable job row + `continue` re-runs `intake→validate`) | CORRECTED from "LangGraph checkpointer": re-entry is engine-agnostic (Temporal-portable), single-source-of-truth (no dual checkpoint state), makes edit-supersede + account-scoped re-derive inherent, and is already durable. The checkpointer contradicts those locked decisions + needs psycopg3. `interrupt()` is an engine-agnostic helper that, under LangGraph, routes the node to a paused `awaiting_input` state — not LangGraph's `interrupt()`/checkpointer. |
| Diff / version | `python-json-patch` server-derived (+ see *Edit vs Continue*) | minimal `STATE_DELTA` + version lineage; the model never authors the patch |

**Anti-patterns avoided:** bespoke event names; two vocabularies; stream-as-source-of-truth (we are durable-first); per-token everything (coarse steps, tokens only for chat); FE coupled to backend internals (self-describing events, ignore-unknown); in-memory event/dedupe state (→ Postgres/Redis); last-write-wins on shared state (→ serialize lock / optimistic version).

**CI gates (locked):** a license gate fails the build on any GPL/AGPL/LGPL/SSPL/BUSL/Elastic transitive dep; a dep-audit gate (Socket/Snyk) fails on new advisories for the JSON-Patch libs; pre-1.0 deps are exact-pinned with no auto-merge of `0.x` minors. The **FE rendering stack is now finalized** — see *Frontend stack* at the end.

---

## Locked decisions (resolving the open + must-fix items)
0. **The SESSION is the durable unit, NOT the job.** `threadId = session` (stable across edits/runs); `runId = job` (per-run, metadata on frames only). The stream, `seq`, frame log, and resume are all **session-scoped** — a new edit spawns a new job but the SAME session stream keeps flowing. No job-level dependency for ordering/resume. The per-job `WorkflowOrchestrationEvent` log stays as orchestration's internal audit; the **durable stream replay source is the session frame log** (conversation_service `recent_push_frames`), into which the gateway projects + stamps a session `seq`.
1. **STATE_DELTAs are PERSISTED in the session frame log** (not transient) → reconnect is a clean *fold*; session `seq` is contiguous. *(Resolves the core correctness hole.)*
2. **One SSE stream per session** (not one multiplexed per-user channel) → per-session `seq == SSE id` makes `Last-Event-ID` resume correct (one id-space per stream). Stream is opened **lazily** — only when the user enters/sends in that chat.
2a. **Session key = `(account_id, user_id, workflow_id)`** for workflow sessions, `(account_id, user_id)` for the main session → **per-user-per-workflow** (privacy: one user's chat is never visible to another). `seq` counter lives on the session row (row-lock).
2b. **History vs live-resume are two layers.** Chat *history* = persisted `Message` rows, loaded on open via `GET /sessions/{id}/messages?limit=N` (paginated, durable forever). `Last-Event-ID` = *live-stream resume only* (replay frames after the last seen on a dropped connection; short window). Both are kept; `MESSAGES_SNAPSHOT` on connect carries the recent history.
3. **First-connect delivery:** a fresh session has no `Last-Event-ID`; the first `GET …/events` **drains the durable session frame log from `seq=0`** before tailing. (Closes the 202 race.)
4. **`seq` = a per-SESSION row counter taken under a row lock** — NOT a Postgres `SEQUENCE` (gappy). The **gateway is the single serialization point**: both write paths (orchestration `/internal/push` + conversation turn fanout) go through it, so it assigns the next session `seq` atomically and persists the frame — no colliding/gapped seq, and `(session, seq)` de-dupe is exact.
5. **`UserInteraction` list is canonical**; `Session.pending_action_json` is only a denormalized hint (the parallel "connect multiple refs" case needs >1 concurrent gate).
5a. **Gates are ACCOUNT/workflow-scoped, not per-user.** Even though chat sessions are per-user, the `UserInteraction` + the satisfied/unsatisfied state are keyed to the **workflow/account** (creds/profiles connect at the account level via `get_readiness`). So once *any* user satisfies a requirement, it's cleared for everyone. On connect the engine **re-derives open gates from shared readiness** — it does NOT blindly replay a per-user prompt — so a second user never re-sees a gate the first already satisfied.
5b. **Stateless-over-durable-log:** each turn computes "what's next" fresh from `next = f(user's command/last message, current workflow_json, readiness)` — reconstructed from persisted Messages + the workflow_json snapshot. No sticky in-memory job state; the command drives a (disposable) job, the session+messages+workflow_json are the truth.
6. **HITL gates have a TTL/expiry** (critical for OTP against a live runtime) → on expiry: cancel the gate, emit `RUN_CANCELLED`/`STEP_ERROR`, define runtime teardown.
7. **Taxonomy includes `RUN_CANCELLED` + `STEP_ERROR`** (a user-cancel / non-fatal step-failure must not masquerade as `RUN_ERROR`).
8. RFC-6902 patches use **`test` ops + all-or-nothing** client application; SSE sends **heartbeat comments**; errors follow **RFC 9457**.

---

## Session model
**Per-user-per-workflow** (privacy: one user's chat is never visible to another). Reuse `conversation_service.Session`:
- **`scope=control_plane`** — the ONE main home session **per user per account** (`workflow_id NULL`), enforced by a partial unique index `(account_id, user_id) WHERE scope=control_plane`. Answers about ANY workflow by reading `workflow_api_service` read models; routes new-workflow intent.
- **`scope=workflow`, `workflow_id NOT NULL`** — EXACTLY ONE chat session **per (account, user, workflow)**, enforced by `(account_id, user_id, workflow_id) WHERE workflow_id IS NOT NULL`.
- **`scope=workflow`, `workflow_id NULL`, `status=draft`** — the transient pre-mint session created the instant new-workflow intent is detected; bound when the durable `workflow_id` exists.

Binding is two-way (already wired): `Session.workflow_id` binds session→workflow; `WorkflowOrchestrationJob.session_id` binds the build/run job back to the originating session. **AG-UI mapping:** `Session.id == threadId` (the **stable durable unit**); each job/turn == `runId` (per-run, disposable — a new edit = a new job, same session). **The session owns the `seq` + frame log** (not the job). **`ref_id` correlates** a chat row ↔ side panel ↔ graph node ↔ the current run.

> ⚠️ Draft uniqueness race: the partial index excludes `workflow_id NULL`, so two concurrent create-intent turns can both create drafts and the second `bind` fails after the job ran. Mitigation: serialize draft creation per `(user_id, control_plane_session)` (advisory lock) or a `draft` partial index keyed on the originating turn id.

## Session lifecycle — the 202 flow
On new-workflow intent in the `control_plane` session, the gateway in ONE transaction:
1. creates the `scope=workflow, status=draft` Session (idempotent on the partial unique index),
2. calls `workflow_api_service` create → enqueues the `start` orchestration command,
3. returns **`202 {workflow_id, session_id, ref_id, job_id}`**, stamping `request.session_id → job.session_id`.

The FE then opens/focuses the new workflow session and `GET …/events` (drains backlog from `seq=0`). On the main session a `CUSTOM{name:'workflow_picker'|'handoff'}` part points the UI at the new session. When the compose node mints the durable `workflow_id`, **bind-workflow** sets `Session.workflow_id` + `status=active`.

**Resume = SSE reconnect, not graph re-entry:** `GET /conversations/sessions/{id}/events` with `Last-Event-ID` replays persisted frames (seq-ordered) then re-emits `MESSAGES_SNAPSHOT` + `STATE_SNAPSHOT`. The job runs independent of the HTTP connection (**disconnect ≠ cancel**; require an explicit `stop`/`cancel` command). A job paused on a HITL gate stays paused durably.

**Main-session routing:** a plain turn is answered in place from read models; a turn *referencing* a workflow attaches that `workflow_id` as **read-only run context without migrating the session** (no panel, no new `ref_id`); a *create-intent* turn spawns a new workflow session (202 flow). Note the main `control_plane` thread holds **no `workflow_json`**, so `STATE_*` events are only meaningful on workflow sessions/panels.

---

## Conversation actions = separate APIs (NO backend NL classifier)
The workflow lifecycle is exposed as a small set of **separate, single-purpose action APIs** — these ARE the conversation agent's tools. The agent does the NL understanding and **picks the action via tool-selection**; the backend never parses intent from free text. (The agent *is* the classifier.)

| User says (NL) | Agent calls (tool / API) |
|---|---|
| "build a GST filing flow" | `POST /workflows` (create — starts authoring, saves draft) |
| "remove this step" / "rename it" / "add an email step" | `POST /workflows/{id}/edit` `{instruction}` (refines draft) |
| "deploy it" / "go live" / "run this" | `POST /workflows/{id}/deploy` (deploy pipeline — provision + promote) |
| "here's my GSTIN" / "I connected the cred" / "approve" | `POST /workflows/{id}/continue` `{inputs, *_refs}` (resumes a deploy paused at gate) |
| "show me what I need to connect" | `GET /workflows/{id}/readiness` (pre-deploy check) |
| "revert to the previous version" | `POST /workflows/{id}/restore` `{from_version_id}` |
| "stop / cancel / delete this" | `DELETE /workflows/{id}` (delete **is** the cancel/stop action) |

Each is a clean, typed endpoint with its own request schema, so the agent's tool catalog maps **1:1** with no overloaded "do-something" endpoint and no NL parsing on the server. The HITL gate answer can flow through `…/continue` directly or via `POST /conversations/sessions/{id}/submit` (which the gateway maps to `continue`). **Resume/edit/cancel all work today via these routes** — the only deferred piece is the agent runtime itself (the chat engine) that selects + fills these tools.

---

## Event taxonomy (AG-UI envelope)
**Envelope on every frame:** AG-UI `BaseEvent{type, timestamp, threadId, runId}` **+ Repkate keys** `{session_id, workflow_id, ref_id, node_id?, parent_id?, seq}`. **Arbitrary-depth nesting = a span model:** any frame may carry `node_id` (this step/substep/op's id) + `parent_id` (the enclosing node's `node_id`; absent = top-level under the run). The FE rebuilds a tree of ANY depth from those edges (like trace spans: `runId`=trace, `node_id`≈span, `parent_id`≈parent). A `TOOL_CALL` is itself a node (`node_id == toolCallId`). The producer uses a `SpanStack` helper so nodes emit correct ids at any depth without threading them by hand. `seq` is the monotonic **per-SESSION** cursor (gateway-assigned, see decision #4) used for ordering, delta application, and `Last-Event-ID` resume (**SSE `id == seq`**); it is continuous across all jobs/edits in the session. `ref_id`/`runId` are correlation metadata, NOT the ordering key.

- **Lifecycle:** `RUN_STARTED{threadId,runId,parentRunId?}`, `RUN_FINISHED{result?}`, `RUN_ERROR{message,code?}`, **`RUN_CANCELLED`**; `STEP_STARTED{stepName}`, `STEP_FINISHED{stepName}`, **`STEP_ERROR{stepName,message}`**. `stepName` = orchestration step (intake/compose/refine/validate/provision/schedule) for build runs, or `workflow_json` `step.id` for execution runs (replaces the bespoke `{step}_started/_completed` strings).
- **Tool** (each substep/connector/portal/extraction/run action): `TOOL_CALL_START{toolCallId,toolCallName}`, `TOOL_CALL_ARGS{toolCallId,delta}` (partial JSON — accumulate, parse only at END), `TOOL_CALL_END`, `TOOL_CALL_RESULT{toolCallId,content}`. Renders the chat chip ("calling GST portal…") and lights the graph node.
- **Text** (assistant chat reply ONLY — the one place token deltas are used): `TEXT_MESSAGE_START/CONTENT/END`.
- **Reasoning** (optional collapsible trail): `REASONING_MESSAGE_START/CONTENT/END`.
- **State** (the `workflow_json` channel → panel + React Flow graph + text view): `STATE_SNAPSHOT{snapshot}` on run-start/reconnect/desync only; `STATE_DELTA{delta=[RFC-6902 ops]}` on every mutation (**persisted**); `MESSAGES_SNAPSHOT{messages[]}` on rehydrate.
- **Custom** (Repkate signals; clients ignore unknown `name` for forward-compat):
  - `open_panel{ref_id, workflow_id?, mode:build|run, panel:{component:<semantic-key>, props?, live_view_url?}, title?}` — see *Panel component registry*;
  - `interaction{kind:confirm|select|connect_ref|collect_input, …}` — the HITL gate (a gate is **NOT** a real agent tool call; see *HITL*);
  - `connect_ref{ref,kind,resolve_at,deep_link}`;
  - `runtime_frame{kind:'screenshot'|'log', ref}` (live browser view rides `open_panel.panel.live_view_url`, not SSE);
  - `workflow_picker`/`handoff`.

**Terminal-event guarantee:** the translator MUST emit terminal frames (`TOOL_CALL_RESULT`, `TEXT_MESSAGE_END`, `RUN_FINISHED/ERROR/CANCELLED`, close open blocks) **even on node failure**, so the UI never sticks "in progress."

---

## Chat ↔ UI contract (event → FE behavior)
FE handling is fixed and table-driven (no per-workflow code). **HITL is a `CUSTOM{interaction}` event, NOT a `TOOL_CALL_*`** — a durable cross-request pause must not masquerade as an agent tool call.

| Event | FE behavior |
|---|---|
| `CUSTOM{open_panel, mode, panel:{component, props, live_view_url?}}` | open/focus the panel; render `component` from the registry with `props` |
| `STATE_SNAPSHOT` / `STATE_DELTA` | update the one state doc → re-render graph + text (+ 3D) + diff |
| `STEP_*`, `TOOL_CALL_*` | progress: chat chip + light/animate the graph node |
| `TEXT_MESSAGE_*` | stream the assistant bubble |
| `CUSTOM{interaction, kind:confirm\|select\|collect_input}` | inline component: yes/no · options · form → `POST …/submit` |
| `CUSTOM{connect_ref, …}` | **Connect →** card → guided-login/credential flow → readiness re-check resumes |
| `RUN_STARTED/FINISHED/ERROR/CANCELLED` | run lifecycle (spinner / done / error / cancelled) |

**Routing split (multi-session):** `TEXT/STEP/TOOL` frames → the **originating user's session only** (private); `STATE_*` frames → **all sessions bound to the `workflow_id`** (shared live state). Collaborators see the graph update without seeing each other's chat.

---

## State sync (`workflow_json`)
`workflow_json` (a column on the job) is THE shared state document. **Single writer = the engine.**
- `STATE_SNAPSHOT{snapshot = WorkflowJson.model_dump(by_alias=True)}` on run-start / reconnect / desync.
- `STATE_DELTA{delta = RFC-6902 ops}` on every mutation (compose adds steps, refine edits a substep, validate annotates, provision attaches runtime, runner marks `step.id` running/done, a requirement is satisfied), computed by `jsonpatch.make_patch(prev, new)`, **persisted in the event log**.
- FE keeps one in-memory `workflow_json` per panel, applies patches with **`rfc6902`** (all-or-nothing; RFC-6902 `test` op to assert base), renders all three views. On a `seq` gap → re-request a fresh snapshot. CI cross-validates that the server's `python-json-patch.make_patch` and the FE's `rfc6902` round-trip byte-compatibly (incl. a no-op-edit → empty-patch test).
- Reconnect = fold persisted frames in `seq` order (snapshot + subsequent deltas). Milestone snapshots are persisted + compacted/capped so replay doesn't balloon.

---

## Workflow lifecycle — Author / Deploy / Run

The orchestration pipeline is split into **three explicit layers**. Only the first two are built in V1; Run is deferred to the runtime agent.

### Author (Composer)
`intake → compose | refine → validate(feedback) → save_draft → END`

- The authoring loop runs on every `create` or `edit` command. It **never provisions** — it only builds and saves the draft.
- **Draft is mutable:** one draft row per workflow, mutated in-place on each edit (dedup on `content_sha256` skips no-op saves). Per-edit history does NOT accrue — history accrues only at deploy (freeze-on-deploy).
- Validate in the authoring path is **feedback-only**: missing refs are recorded on the draft, but never block authoring.
- Terminal node: `save_draft` — sets `workflow.draft_version_id` to the draft version, leaves `active_version_id` unchanged (the live version keeps running).

### Deploy (Orchestrator)
`intake → validate(gate) → [awaiting_input → END] → provision → schedule → promote → complete`

- Triggered by the explicit `deploy` command. The readiness gate is **authoritative here** — missing refs block the deploy and pause at `awaiting_input`.
- `continue` re-enters at `validate` (re-entry model, durable job row, no checkpointer).
- On provision: captures `(draft_version_id, active_version_id)` **before** the promote call, then:
  1. Promote the draft → active (flip DB pointers).
  2. Provision the **new version's** runtime (`workflow_version_id = draft_version_id`).
  3. Best-effort deprovision the **old version's** runtime (`workflow_version_id = old active_version_id`).
  4. Schedule (if the workflow has a cron).
  5. Complete.

### Run (Execution) — `workflow_execution_service`
The 3rd layer: triggers + tracks **version-pinned runs** of a workflow's live version. It's
a queue-driven, **event-style control plane (NOT a 4th LangGraph)** — execution happens
*inside* the (future) sandbox and is reported back; the host reacts to commands.

- **One command queue, many producers via `RunTriggerPort`:** manual + scheduler today
  (proactive/email/connector later) all publish the same `trigger_run` command — the single
  producer seam. The scheduler's outbox publisher calls `RunTriggerPort` (satisfied by the
  execution service) instead of the legacy invocation message; the outbox idempotency key
  flows through for end-to-end dedupe.
- **Run lifecycle** (command worker → `handle_command`):
  `skip-if-running → resolve live version → create run(+metadata) → ensure runtime →
  RUN_STARTED → execute (stub) → collect outputs → RUN_FINISHED`.
- **Overlap = skip-if-running** (queued/running run for the workflow ⇒ drop the new trigger;
  avoids double-filing).
- **Executor is swappable (`ExecutorPort`)** — V1 = `StubExecutor` (inline, synthetic output);
  the real sandbox agent drops in behind the same port later with no control-plane change.
- **Two tables:** lean `workflow_run` (status + `workflow_version_id` pin + timing, for the run
  feed + the in-flight check) and `workflow_run_metadata` (inputs/outputs/summary/error, for the
  detail view). Output post-processing is **folded into this module** (`OutputCollectorPort`).
- **Error surfacing (reuse, no new monitor):** a failed/errored result → run `failed` +
  `error_json` + `RUN_ERROR`. Runtime/agent liveness stays the provisioning
  heartbeat/reconciler's job; the agent reports its own degradation via the existing
  `RuntimeStatusPort.report_state` / heartbeat.
- **Streaming:** runs emit AG-UI `RUN_STARTED/STEP_*/RUN_FINISHED/RUN_ERROR` via the existing
  conversation push, keyed by `session_id`+`ref_id`; an unattended scheduled run (no session)
  is record-only.

### Version model
Three status values (no new statuses — existing `workflow_version.status`):

| Status | Meaning | Count per workflow |
|---|---|---|
| `draft` | In-progress, mutable authoring draft | 0 or 1 |
| `active` | Live / running | 0 or 1 |
| `superseded` | Previously-live (history/audit) | 0..N |

**Two pointers on the `Workflow` row:**
- `draft_version_id` — the in-progress draft (set at create; cleared at deploy).
- `active_version_id` — the currently-live version (NULL until first deploy).

A workflow can hold **both** pointers simultaneously (coexistence): the live version keeps running untouched while a new draft is authored. DB partial-unique indexes enforce at-most-one active and at-most-one draft per workflow.

**Lifecycle transitions:**
| Event | draft_version_id | active_version_id |
|---|---|---|
| Create | v1 (draft) | NULL |
| Edit (authoring) | same v1 (mutated in-place) | NULL |
| Deploy (first time) | → NULL | v1 |
| Edit a live workflow | new vN (branched from active) | unchanged (live) |
| Redeploy | → NULL | → vN |

### Version-isolated runtimes
`WorkflowRuntime` is keyed by `(workflow_id, workflow_version_id, backend)` — each deployed version gets its own runtime row. Redeploy = provision new version's runtime + deprovision old version's runtime (best-effort teardown; never aborts a successful deploy). No in-place reconcile across versions.

### Workflow listing — state badge
The badge is **derived from the two pointers alone** (no job join needed):

| active_version_id | draft_version_id | Badge |
|---|---|---|
| NULL | set | **draft** |
| set | NULL | **live** |
| set | set | **live · editing** |
| — | — | status (paused / archived) |

### New endpoints (V1)
| Endpoint | Method | Notes |
|---|---|---|
| `/workflows` | GET | Paginated list with badge (keyset cursor). |
| `/workflows/{id}/deploy` | POST | 202 — trigger the deploy pipeline. `{force?}` (reserved). |
| `/workflows/{id}/readiness` | GET | Pre-deploy readiness preview (same check the gate enforces). |
| `/workflows/{id}/versions` | GET | Version history (draft / live / previous), newest first. |
| `/workflows/{id}/versions/{vid}` | GET | Read-only view of a specific version's `workflow_json`. |
| `/workflows/{id}/restore` | POST | Clone a previous version into a new draft. |
| `/workflows/{id}/run` | POST | 202 — manually trigger a run of the live version (`trigger_run`). |
| `/workflows/{id}/runs` | GET | A workflow's runs, newest first (lean; keyset cursor). |
| `/runs/{id}` | GET | Run detail (run + metadata: inputs/outputs/summary/error). |

> **Deferred with the sandbox agent:** the real in-container executor (`ExecutorPort` impl) +
> run-facing ingest (async sandbox→host reports), live KasmVNC view, HITL-during-run
> (OTP/approval via interrupt/continue), deploy↔run in-flight wait/force, real output
> packaging, and proactive/email/connector triggers.

---

## Edit vs Continue (artifact vs execution)
Two different things, two different mechanisms:
- **Artifact** = `workflow_json` — versioned durable DATA (`workflow_version`, `parent_version_id`).
- **Execution** = a LangGraph job/run (run-to-completion; resume via the `continue` command + durable job row, **not** an engine checkpoint).

**Continue** (resume a HITL pause): a `continue` command re-runs the graph from `intake → validate` with the answer applied (the durable job row carries `workflow_json`/requirements/phase). The pause survives restarts because the **job state is in Postgres** — no engine checkpoint. `validate` re-derives readiness from shared account state, so account-scoped gates resolve for free. *(Decided over LangGraph's checkpointer: re-entry is engine-agnostic, single-source-of-truth, and makes edit-supersede trivial — see the Standards table.)*

**Edit the workflow content** — NOT a checkpoint resume. It is:
1. composer receives **`(previous workflow_json + edit command)`** → returns the new `workflow_json` (edits are diffs, not rewrites — higher quality, less drift);
2. persist a new `workflow_version` with `parent_version_id` (lineage / revert / audit);
3. emit `STATE_DELTA = jsonpatch(prev, new)` (wire carries the minimal diff; FE applies it to state it already holds);
4. run a **cheap re-validate** on the new definition. Heavy provision/run is a separate explicit job.

**Edit while a job is in-flight/paused:** the edit **supersedes** the job → emit `RUN_CANCELLED`, apply the edit, the **session continues**. We never surgically patch a live checkpoint whose artifact changed under it (fragile if the paused node was deleted). *(LangGraph `update_state()`/time-travel exists for "edit an intermediate build step and replay from there" — noted for later, not V1.)*

**Composer I/O + deterministic diff pipeline (validated against Claude artifacts / Cursor / Aider edit-format data — models emit intent, the server computes the diff):**
1. Composer input = `{previous_workflow_json (full), edit_command (NL), capability_manifest, parent_version_id}`; always send the full prior doc (drift control). Output via PydanticAI = the **full, schema-valid** `workflow_json`, **echoing unchanged node/edge IDs** (stable IDs = minimal diffs + no React Flow node remount). *(V1.5: a `targeted-edit-ops` mode for large graphs; the server still computes the wire diff.)*
2. **Validate** the candidate against schema + capability registry; bounded **repair retries (≈2)**; never ship unvalidated output.
3. **Canonicalize** prev & new (stable key order, sorted edge lists, normalized IDs, stripped derived fields) **before** diffing. *(Unit test: a no-op command yields an empty patch.)*
4. Persist a **full immutable `workflow_version` snapshot** `{id, parent_version_id, workflow_json, created_by, edit_command, content_sha256}` — **NOT patch chains**.
5. **Server** computes `patch = python-json-patch.make_patch(canonical(prev), canonical(new))`; the model NEVER authors the patch (models emit valid-but-wrong patches → silent corruption).
6. Emit `STATE_DELTA` carrying **`workflow_version_id` + `parent_version_id` + base `content_sha256`**; the FE **rejects a patch whose base ≠ its current version** → fresh `STATE_SNAPSHOT` resync.
7. **Revert** = a new version cloning the target ancestor's snapshot (forward-only) → `STATE_DELTA = make_patch(current, target_snapshot)`. Never invert patches.
8. **Retention:** full snapshots for N recent + all run-pinned/named versions; compact older to patch-from-nearest-snapshot in cold storage (never delete a run-referenced version).

---

## Concurrent edits / multi-session
- **Shared live view:** any committed change fans `STATE_DELTA` to **all sessions bound to that `workflow_id`** — collaborators see edits in real time. *(STATE_* fanout deferred — see #10 Part 2.)*
- **V1 concurrency = single-editor lock, EDITS-ONLY (built, #10 Part 1):** only one edit may be in flight per workflow. There is **no separate lock column/TTL** — the in-flight edit *job* IS the lock (`holds_edit_lock`: an edit job in `queued|running|awaiting_input`). On a new edit, `orchestrator.edit` checks the latest job:
  - **different user holds the edit lock** → blocked with **`WorkflowBusyError`** ("someone else is editing this workflow") — a 409.
  - **same user** redirecting their own open session (a paused compose/edit gate, or an edit they're iterating on) → **supersede** (cancel the prior), so the stale gate doesn't linger.
  - **otherwise** (no in-flight edit, or a different user's non-edit compose/run) → **proceed** — runs and edits are *not* serialized against each other (edits-only scope).
  - **lock release:** automatic when the edit job leaves those statuses; a crashed editor stuck `awaiting_input` is freed by the **gate-TTL reaper**. `failed` is deliberately excluded from the lock so an abandoned-failed edit can't block forever.
- *(Upgrade path: optimistic concurrency on `workflow_version` — base-version check, first writer wins, second rebases — only if true parallel editing is ever wanted. Rejected for V1 to keep it simple per "only one can edit at a time.")*
- **Gates are account-scoped** (decision 5a): if user A satisfies a requirement, user B is not re-prompted.

---

## Side panel (generic, backend-decided)
When the gateway or the intake/compose node detects flow-creation/-execution intent, it emits
`CUSTOM{open_panel, mode:'build'}` **before** the first `STATE_SNAPSHOT`. The FE opens the panel and
streams subsequent `STATE_*` + `STEP_/TOOL_CALL_` into it (keyed by `ref_id`); the chat bubble keeps
only `TEXT_MESSAGE_*` + compact step summaries. On provision-complete/run-start a second
`open_panel{mode:'run'}` flips the SAME panel build→run; the runtime control plane posts run
progress to the existing `/internal/conversations/push` ingress with the workflow `session_id` + `ref_id`.
**Rule (codified, testable, never per-workflow):** *an orchestration/run job carrying a `ref_id` opens
the flow panel; mode build→run on provision-complete.* Read-only status answers (a `workflow_id` but
no new job/`ref_id`) do NOT open the panel.

> Panel-open is **deterministic, not a classifier**: a job carrying a `ref_id` opens the panel (build→run on provision-complete); read-only status answers (no job/`ref_id`) never do. No NL/confidence model — the agent opens a flow by *calling the create/edit/continue action API* (which mints the job + `ref_id`), and the codified rule does the rest.

---

## Panel component registry (backend names, FE renders)
**Validated as the 2026 industry-standard generative-UI pattern** (Vercel `json-render`, assistant-ui `GenerativeUI`, LangChain gen-UI all converged on name+props → registry; AG-UI `CUSTOM` is the sanctioned extension point). The backend sends a **stable semantic key + props (data only, never JSX)**; the FE resolves key → component via a **closed allowlist** (pure table lookup — no `eval`, no dynamic import). Locked shape:
```
CUSTOM{ open_panel, value:{ panel_id, component, component_version, mode, props, live_view?, correlation? } }
```
- `component` ∈ built-ins `{workflow_graph, run_live(_view), diff_view}` (+ extensible custom keys); omitted ⇒ default `workflow_graph`.
- **`component_version`** (integer) on the wire — bump ONLY on a breaking prop-schema change (additive optional props don't bump). Resolution order: `component@version` → latest registered major → typed **Fallback** panel.
- **`panel_id`** stable per *logical* panel (so `STATE_DELTA` can target it); `mode` ∈ `{replace, append, update}` (+ `close` for lifecycle).
- **Per-key prop schema (mandatory):** a **Zod schema per `(component, major)` lives in a SHARED package** imported by BOTH the gateway (validate on emit) and FE (validate on render), pinned to an **exact version** across both repos. The allowlist constrains *which* component, NOT the props — so prop validation is where XSS/injection is stopped: **fail-closed** to the Fallback on a schema mismatch (never best-effort), block `javascript:`/`data:` URLs, forbid any markup-bearing/`dangerouslySetInnerHTML` prop, treat all props as untrusted.
- **Catalog-version handshake:** the FE advertises its supported catalog version at session connect → the gateway chooses a key/version the client can render (graceful degradation) instead of emitting something unrenderable.
- **Unknown-key fallback:** an unrecognized `component` ⇒ typed Fallback panel ("update needed" + raw props in `<details>`) + telemetry — **never throw to a blank screen**.
- Live run STATE flows via `STATE_DELTA` keyed to `panel_id`, **NOT** re-sent in `props` (re-sending duplicates the channel + breaks resume).
- Adding a panel = a new key, **not** a protocol change. *(We own the ~50-line resolver; `json-render`/assistant-ui are references, not dependencies — keeps us off their `0.x` churn.)*

---

## Human-in-the-loop (one generic loop)
A node needing a human calls `NodeContext.interrupt(payload)` with a workflow-agnostic shape:
`{kind: 'confirm'|'select'|'connect_ref'|'collect_input', ref_id, prompt, options?, required_ref?:{ref,kind,resolve_at}, schema?, ttl}`.

`interrupt()`:
1. persists a `UserInteraction` row (type mapping: confirm/select→`approval`, connect_ref→`guided_login`/`missing_requirements`, collect_input→`runtime_user_input`), mirrors a hint to `pending_action_json`, sets `job.phase=awaiting_input`, sets a **TTL**;
2. emits the generative-UI frames — `CUSTOM` for the gate (gate ≠ a real agent tool call) carrying the payload, plus for `connect_ref` the unsatisfied `get_readiness` ref + a deep-link into the existing `guided_login`/`credential_vault` flow.

FE renders by `kind`: confirm=yes/no, select=options, connect_ref=**Connect** button, collect_input=fields. The user answers via `POST /conversations/sessions/{id}/submit {ref_id, interaction_id, value}` (or by completing the connect flow). The gateway completes the `UserInteraction`, clears the hint, and publishes the orchestration **`continue`** command → the graph re-runs `intake→validate` with the answer applied (the durable job row carries it; `validate` re-derives readiness, so account-scoped gates clear without re-prompting). Multiple concurrent refs use the parallel-map form (`{interaction_id: answer}`), rendered as an approval-inbox; the `UserInteraction` list is canonical. **On TTL expiry:** cancel the gate, `RUN_CANCELLED`/`STEP_ERROR`, define runtime teardown. Reserve gates for real needs (missing refs, approvals, OTP, destructive) — auto-proceed on safe steps.

**Declarative inputs (the "fixed approach", validated):** the `interaction` payload is a **hybrid** — a closed set of typed `kind`s as the outer discriminator, and the `collect_input` kind carries a **constrained field descriptor** (NOT arbitrary JSON Schema):
- `confirm` → `{prompt, confirmLabel?, cancelLabel?, destructive?}`
- `select` → `{prompt, options:[{label,value,description?}], multi?}`
- `connect_ref` → `{prompt, refType, provider?, requiredScopes?, deepLink:{route,query}}`
- `collect_input` → `{prompt, fields:[{name,label,type:text|otp|number|secret|email, required?, pattern?, min?, max?, options?}]}`

**Renderer = hand-rolled, on already-installed deps** (the web repo already ships this exact pattern: a Zod discriminated-union, a kind→component registry, a generic submit). One `<InteractionRenderer>` dispatches by `kind`; `collect_input` uses the shadcn `form` (react-hook-form + `zodResolver`). **`react-jsonschema-form` is rejected for V1** (Apache NOTICE burden, React-19 peer not declared, MUI/Chakra theme conflicts with shadcn/radix). The contract is the **typed-kind + constrained descriptor**, validated by **Zod 4 as the single boundary**.

**Hard rules (locked):** (a) ALL HITL renders from durable AG-UI frames and resumes via the single `POST …/submit → Command(resume)` — **AI-SDK `needsApproval` is forbidden** for orchestration HITL (it would fork state off the durable log and break resume). (b) The kind/field enums are generated from **one source into both Zod (TS) + Pydantic (Py)** so backend & FE never drift; the inbound boundary **rejects** unknown `kind`/field-`type` (fail loud) while the UI registry falls through to a safe null. (c) **Secrets/OTP never traverse the frame log or chat history** — secret-typed fields POST directly to the write-only credential API; `submit` carries only a reference/ack (CI invariant test).

---

## Runtime (sandbox) progress — dual channel
The run executes inside a **remote** Docker sandbox (Steel Browser / Playwright / browser-use, KasmVNC). Progress is shown via **two channels**, reusing existing infrastructure:

**A. Structured events (same SSE/AG-UI stream as build):** the runner emits per-step callbacks (browser-use `on_step` / Playwright instrumentation) and POSTs them to the **runtime-facing internal endpoint** (the provisioning two-port split) carrying `{run_id, ref_id, session_id}`. The gateway projects them to AG-UI `RUN_STARTED → STEP_*/TOOL_CALL_*/CUSTOM{runtime_frame|screenshot} → RUN_FINISHED/ERROR` → session frame log → SSE → chat timeline + graph-node highlight. (No new transport; identical to build progress.)

Screenshots ride Channel A **by reference only** — `CUSTOM{screenshot, step_id, url, ts}` where `url` points at object storage; **never base64/binary in SSE** (SSE is UTF-8 text only; inlining bytes bloats the frame log + breaks resume).

**B. Live media (NOT over SSE):** the live browser = an `<iframe>` at a tokenized live-view URL carried in the `open_panel` payload. **Reuse the already-locked KasmVNC** (its HTML5 client is a noVNC fork over WebSocket) as the **single** live-view surface — do NOT stand up a second CDP-screencast transport for V1, because KasmVNC also provides the interactive **takeover** you already need for login/OTP/CAPTCHA (one transport, two modes). Locked `open_panel.run` payload:
```
open_panel.value.live_view = {
  transport: "kasmvnc",              // enum: kasmvnc | screenshot_fallback
  url: "<gateway>/live/<run_id>?t=<short-jwt>",
  interactive: false,                // false = read-only (pointer-events:none); true = takeover
  controls: false, expires_at, aspect
}
correlation = { current_step_id }    // ties live view ↔ highlighted graph node ↔ timeline
```
- **Correlate by `step_id`/`run_id`, never timestamps** — the same `step_id` appears on `STEP_/TOOL_/screenshot` events and `correlation.current_step_id`, so timeline, graph highlight, and live iframe stay in lockstep.
- **Security:** short-TTL signed token scoped to `(account,user,run_id)`, FE refreshes before `expires_at`; the **gateway proxies the WS** (container KasmVNC port never internet-exposed); iframe `sandbox` + `pointer-events:none` read-only, input only in `takeover`; KasmVNC clipboard/file-transfer stay disabled (Chromium URL-allowlist + egress-allowlist remain the real guardrails). The gateway proxy MUST set `CSP: frame-ancestors <FE-origin>` and strip/override `X-Frame-Options` on KasmVNC responses (else the iframe is blocked); FE adds the gateway origin to `frame-src` (and KasmVNC WS to `connect-src` if using native noVNC).
- **Licenses:** noVNC = **MPL-2.0 (weak/file-level copyleft)** — safe bundled unmodified; if patching a noVNC core file, disclose that file. Prefer iframe-embedding KasmVNC's served client (no FE redistribution). KasmVNC = **GPLv2** — fine as a standalone in-container server (no linking); if we ever **distribute** the Docker image on-prem, include a written source offer + pin the KasmVNC commit.
- *(V2: `rrweb` (GA 2.0.1, MIT) `run_replay` panel for finished-run time-travel; CDP screencast only if we move to ephemeral runtimes that don't need a full display stack.)*

**Liveness watchdog:** no runtime events for N seconds AND container unhealthy (provisioning heartbeat/reconciler) ⇒ `STEP_ERROR`/`RUN_ERROR` + `close_panel` + teardown. Fleet-level two-cadence observability stays separate from this per-run user-facing progress.

---

## `/capabilities` (the fin.ai command palette)
`GET /capabilities` exposes the catalog (id, kind, label, description, `required_ref_kinds`, params, portal/connector). Enrich each entry by joining `get_readiness` → `connected | needs_connect` + which refs to connect. FE filters as the user types (catalog is small/curated); each suggestion shows what it does + a **Connect →** CTA (→ `connect_ref` HITL) when unconnected. Semantic ranking (`POST /capabilities/suggest`) is a later enhancement.

---

## Retention & storage tiering (keep the DB flat)
Growth comes from **frames** (+ the per-job event audit log), NOT chat messages — so they get different policies. (No engine checkpoints exist — resume is the durable job row + re-entry.) Three tiers:

| Data | Tier / store | Policy |
|---|---|---|
| **Chat messages** (user/assistant turns) | Primary Postgres `conversation_message` | **Keep, paginate. NOT deleted, NOT archived (yet).** "Last 20" is a *read window* (model context + initial view), never a delete threshold. Cheap (tens of rows/conversation). |
| **Frames** (STEP/TOOL/STATE_DELTA ticks) | Primary Postgres (short window) | **Compact + prune.** Keep last-N + the latest `STATE_SNAPSHOT` per session; drop deltas older than the snapshot and runtime frames for terminal runs past the resume window (`conversation_frame_retention_sec`). Never persist token deltas per-tick. |
| **Per-job event audit log** (`WorkflowOrchestrationEvent`) | Primary Postgres | **Prune.** Keep for terminal-run audit window, then prune (it's not the stream's resume source). |
| **Artifacts** (screenshots, files, recordings) | **Object storage** (`StoragePort`/`ObjectStore`) | By URL reference; the compacted **run-summary + artifacts** is the durable audit, NOT the raw frames. |

- **Long-session context:** window the last ~20 messages **+ a rolling summary** of older turns (when the chat engine lands) — don't just drop old context.
- **Archival is scale-later:** when chat truly grows (years), detach an old time-partition of `conversation_message` or dump closed conversations as JSON to object storage — *not* a sibling "archive" table in the same DB (saves nothing).
- **Reuse the existing prune pattern** (`scheduler_outbox` prune + reconciler worker) for the frame-prune + audit-prune worker.

## Backend build order (each unblocks the next)
1. **Session frame log (the durable stream, SESSION-scoped):** a per-session, seq-ordered, persisted frame store (reuse conversation_service `recent_push_frames`) holding the projected AG-UI frames incl. `STATE_DELTA`. `seq` = a counter on the **session** row (row-lock), continuous across all jobs/edits; `SSE id == session seq`. Nesting (`node_id`/`parent_id`) rides inside the frame JSON — no columns needed (only `seq` is a column). (The per-job `WorkflowOrchestrationEvent` log stays as orchestration's internal audit; it is NOT the stream's resume source.) Migration (trivial now — chain is clean).
2. **AG-UI translator** in the orchestrator event path (`graph/context.py publish_event` / `orchestrator._apply_event`): map internal events + `part` → AG-UI frames; widen `ConversationPushPort.publish_part → publish_event(typed frame)`; guarantee terminal events.
3. **Un-defer the streaming slice** of `conversation_service` (sessions + push + SSE + submit). **One EventSource per session** + durable backlog drained from `seq=0` on first connect + SSE heartbeats. Keep its chat engine deferred (main session answers from read models).
4. **State sync:** add `jsonpatch`; compose/refine/validate/provision/runner nodes emit `STATE_SNAPSHOT/DELTA`; expose `GET …/workflow_json` for desync snapshots.
5. **Generic HITL:** `NodeContext.interrupt(payload{kind,…,ttl})` → `UserInteraction` + frames; submit→complete→`continue` (re-run `intake→validate`, durable job row); `connect_ref` via capabilities/readiness; gate TTL. *(Re-entry, not LangGraph checkpointer — see Standards table.)*
6. **`open_panel`** emission (build→run) + the **202 create-with-new-session** flow + intent classifier hook. *(M4 done: `builders.open_panel` + `PanelComponent`/`PanelMode`/`PANEL_CONTRACT_VERSION`; translator emits `open_panel{mode:build, workflow_graph}` at run-start (before the first STATE_SNAPSHOT). The 202 bundle already exists — `workflow_api.create_workflow(session_id)` stamps `job.session_id` + returns `{workflow_id, session_id, ref_id, job_id}`; desync = `WorkflowReadAdapter.get_workflow` (returns `workflowJson`). Deferred: `mode:run` flip + `live_view` (M7 runtime); session→workflow rebind (workflow_api adapter). NO backend NL intent-classifier — the conversation agent calls the **separate action APIs** (create/edit/continue/delete) as tools; only the agent runtime (chat engine) is deferred.)*
7. **`/capabilities`** route + readiness enrichment.
8. **Durability:** ~~move idempotency dedupe to Postgres/Redis~~ + add `stop`/`cancel` (+ `RUN_CANCELLED`). *(Resume durability already covered by the durable job row + re-entry — no engine checkpoint. Queue command/event dedupe is durable when a redis/rabbit backend is configured. **Part A DONE:** delete = stop/cancel — `orchestrator.delete` cancels the in-flight non-terminal run via `ctx.cancel` → `RUN_CANCELLED` before teardown; "disconnect ≠ cancel" holds (job runs independent of SSE). **Part B DEFERRED:** durable HTTP `Idempotency-Key` store (Postgres `request_idempotency` table) on create/edit/continue/delete — do when duplicate-job retries appear.)*
9. **Edit/version slice + Author/Deploy split. DONE:**
   - **Author/Deploy/Run split:** authoring (compose/refine → save_draft) is now a separate pipeline from deploy (validate-gate → provision → schedule → promote). See *Workflow lifecycle* section above.
   - **Mutable-draft versioning (revised from "immutable per-edit"):** one draft row per workflow, mutated in-place on each edit (`content_sha256` dedup skips no-ops). History accrues only at deploy (freeze-on-deploy); `parent_version_id` lineage is preserved. `workflow_version.status` ∈ {draft, active, superseded}; `Workflow` carries both `draft_version_id` + `active_version_id` (coexistence — live keeps running while a new draft is authored).
   - **Partial-unique indexes** enforce at-most-one active + at-most-one draft per workflow at the DB level.
   - **Version-isolated runtimes:** `WorkflowRuntime` keyed by `(workflow_id, workflow_version_id, backend)`; redeploy = provision new version + deprovision old.
   - **Version history + restore:** `GET /workflows/{id}/versions` lists history; `POST /workflows/{id}/restore {from_version_id}` clones a version into a new mutable draft (forward-only restore).
   - **Shared readiness validator** (`workflow_validation_service`) exposed at `GET /workflows/{id}/readiness` for pre-deploy UI preview — same check the deploy gate enforces.
   - *(Deferred: `version_id`/base-`sha` in `STATE_DELTA` + FE base-guard resync — the lineage is in place when needed.)*
10. **Concurrency:** _Part 1 DONE_ — single-editor lock, **edits-only**, derived from the in-flight edit job (`holds_edit_lock`); diff-user → `WorkflowBusyError` (409), same-user → supersede, non-edit/diff-user run → proceed; auto-release on terminal + gate reaper for crashes. _Part 2 deferred_ — fan `STATE_*` to all sessions bound to the `workflow_id` (private `TEXT/STEP/TOOL`, shared `STATE_*`) + `base_sha` on `STATE_DELTA`.
11. **Runtime progress:** runtime-facing internal event ingest → AG-UI projection; `open_panel{run_live, live_view_url}` (tokenized KasmVNC) + per-run liveness watchdog.
12. **Panel registry:** _DONE_ — `PANEL_REGISTRY` (single source of truth) maps each `PanelComponent` → `PanelSpec{title, modes, required_props, requires_live_view}`. `builders.open_panel` validates on emit (`validate_panel`): unknown key / unsupported mode / missing required prop / live-view mismatch → **`PanelContractError`** (fail-fast; backend is the trusted producer). Every panel rides a `fallback{title}` so the FE degrades on an unknown/newer key; FE advertises its max `PANEL_CONTRACT_VERSION` and renders `fallback` when `component_version` is newer. Extensibility = a new `PANEL_REGISTRY` entry, NOT an arbitrary component string. Built-ins: `workflow_graph`{build,run}, `run_live`{run, +live_view}, `diff_view`{build, props base/target_version_id}.
13. **Retention worker:** _DONE_ — `ConversationRetentionWorker` (own sleeping loop like the gate reaper; started ONLY when `conversation_retention_enabled`). `ConversationRepository.prune_frames` is **snapshot-safe**: deletes stream frames (`seq` not null) beyond the per-session newest `conversation_frame_keep_last_n` AND strictly below that session's latest `STATE_SNAPSHOT` seq, and older than `conversation_frame_retention_sec` (0 = no TTL guard) — so the retained tail always begins at a snapshot and SSE resume stays correct; bounded `LIMIT` per sweep. **Event-audit prune** (`WorkflowOrchestrationEventRepository.prune_for_terminal_jobs`) deletes audit rows for terminal jobs (completed/failed/cancelled) older than `orchestration_event_retention_sec`, **folded into the existing gate-reaper sweep** (no extra loop). Pattern mirrors `scheduler_outbox` (bounded delete + `func.now()` cutoff). *(No engine checkpoints to GC — resume is the durable job row.)*
    - **Cadence decision:** plain self-contained loops (gate-reaper-style), gated by config; **no** advisory-lock leader guard in V1 (the prunes are idempotent bounded DELETEs — safe under multi-replica, just mildly redundant). Production upgrade if needed: `pg_try_advisory_lock` leader guard, or an external k8s CronJob. *(SQL semantics — JSONB `->>`, window functions — need a live DB; unit tests cover the wiring, not the SQL.)*

---

## Risks / open items (tracked)
- Gapless `seq` under two concurrent writers → the **gateway is the single serialization point** (per-SESSION row counter, NOT a SEQUENCE); de-dupe on `(session_id, seq)`.
- Replacing the bespoke `Part` taxonomy is a breaking FE/BE contract change → coordinated cutover + a legacy-parts mapping shim for persisted `Message.parts_json`.
- SSE per-session connection fan-out at scale (many open panels) — acceptable for V1; revisit if connection count balloons.
- Draft-session uniqueness race (above) — serialize draft creation.
- ~~Intent classifier precision (panel open)~~ — **dropped**: panel-open is deterministic (job with `ref_id`), and conversation intent → action is the agent's tool-selection over the separate action APIs, not a backend NL model.
- Persisted snapshot/delta frames per `ref_id` must be capped/compacted.
- Main session "answer about any workflow" is read-model-only until the chat engine is un-deferred (V2) — gate complex NL behind cheaper models when revived.
- (Standards to fold in opportunistically) RFC 9457 errors, W3C Trace Context (`traceparent`) propagation across gateway→engine→runtime, Idempotency-Key header semantics.

---

## Frontend stack (OSS) — LOCKED (adversarial vetting complete)
Vetted across 5 dimensions × 2 adversarial lenses (license / maintenance / fit / anti-pattern). **The vetting overturned three preliminary picks** (no assistant-ui, no RJSF, `rfc6902` not `fast-json-patch`) and hardened the rest.

| Concern | LOCKED choice | License | Why / correction |
|---|---|---|---|
| Base (installed) | Next 15 App Router · React 19 · **Vercel AI SDK v6 for chat-tokens ONLY** · React Flow `@xyflow/react` · zod 4 · react-hook-form + `@hookform/resolvers` · shadcn/radix · `streamdown` · `use-stick-to-bottom` · `cmdk` | MIT / Apache-2.0 | already shipping; the AI SDK must NOT own the live run stream (no dual source of truth) |
| AG-UI stream consumer | **`@ag-ui/client` behind ONE thin adapter** (canonical 16-event + STATE_DELTA parser); hand-rolled SSE SDK extension as documented fallback | MIT (repo) | exact-pin `0.0.x`; drags zod v3 + rxjs → resolve via overrides; npm license field empty → SBOM MIT override |
| Generative-UI shell | **NONE — build on installed `streamdown` + `use-stick-to-bottom` + shadcn/radix** | — | **assistant-ui REJECTED** (its shell value is already installed; it dups radix/zustand + pulls assistant-cloud). **CopilotKit REJECTED** (CopilotRuntime duplicates our locked single-writer backend). Reconsider assistant-ui only after a spike proves its a11y/inline-approval beats hand-rolling |
| State patch (FE) | **`rfc6902` (chbrown)** | MIT | actively maintained, zero-dep; **`fast-json-patch` rejected** (dormant since 2022, prototype-pollution CVE class) |
| State patch (server) | **`python-json-patch`** | BSD | canonical RFC-6902 Python impl |
| HITL inputs | **hand-rolled typed-kind + Zod 4 + shadcn `form`** | MIT | **RJSF rejected** (Apache NOTICE, React-19 peer undeclared, MUI/Chakra theme clash) |
| Panel registry | **own ~50-line resolver** | — | `json-render` / assistant-ui `GenerativeUI` are references, not deps (avoids their `0.x` churn) |
| 3D (lazy) | **`react-force-graph-3d`** (Three.js) | MIT | `next/dynamic({ssr:false})`, never in initial bundle |
| Live view | **iframe-embed KasmVNC** (noVNC fork) | noVNC MPL-2.0 / KasmVNC GPLv2 | see *Runtime progress* for the copyleft guardrails; `rrweb` (MIT, GA) reserved for V2 replay |

**Guardrails (locked):** exact-pin every `0.x`/pre-1.0 dep; no auto-merge of `0.x` minors; CI license gate (fail on GPL/AGPL/LGPL/SSPL/BUSL/Elastic *linked* deps) + dep-audit gate; SBOM SPDX override = MIT for `@ag-ui/*` (empty npm license field, repo is MIT); dedupe `zod`/`radix`/`nanoid` in the lockfile; harden the JSON-Patch apply path against `__proto__`/`constructor`/`prototype`; the shared panel prop-schema package is exact-pinned across gateway + FE.

**Spikes to clear before FE integration (not blocking the backend build):** (1) resolve the **zod v3 (ag-ui) vs v4 (app) dual** via `overrides` + `zod/v4` subpath; (2) confirm `@ag-ui/client` surfaces `CUSTOM` (`open_panel`) as a subscribable hook (where the registry hangs off); (3) Next 15 RSC boundary — render the thread/panels as client components; (4) gateway `frame-ancestors` + `X-Frame-Options` handling for the KasmVNC iframe.

---

## Relationship to the frontend
This doc is the server half of `repkate-web-platform/docs/FRONTEND_SDK.md`. They meet at: the
**AG-UI event stream** + the **`workflow_json` `STATE_SNAPSHOT`/RFC-6902 `STATE_DELTA`** model. The
backend stays engine-agnostic (Temporal-portable); the gateway is a stateless, resumable projection
of the durable event log. Neither half hardcodes a workflow.
