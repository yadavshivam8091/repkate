# Frontend Integration Plan

> Companion to [`FRONTEND_SDK.md`](./FRONTEND_SDK.md) (the locked stack). This doc locks the
> **production module structure**, the **reuse map**, the **API-contract integration**, and the
> **Phase-1 milestone** (the create-and-watch-a-workflow loop).

## Context

The web repo already ships the locked stack (Next 15 / React 19 / shadcn `radix-nova` / Vercel AI
SDK / React Flow / NextAuth / React Query) and a scaffolded `lib/sdk/`. Auth, login/register,
profile, and user-management are **already working** and stay as-is. The remaining work is to (a)
re-shape the codebase into **production-grade vertical modules** (mirroring the backend's modular
monolith), (b) **reuse** the substantial existing SDK/chat code rather than rebuild, and (c) wire
the **real backend contracts** to deliver the first end-to-end experience: *create a workflow from
the composer and watch it build live, answer HITL gates, edit/continue/delete*.

## 1. Target structure — feature modules + shared SDK core

```
app/                      # routing only — pages compose features (kept thin)
features/                 # vertical slices ("modules"), each self-contained
  conversation/  api/ hooks/ components/ types.ts   # sessions, chat view, SSE bridge, submit
  workflow/      api/ hooks/ components/ types.ts   # create/continue/edit/delete + composer + graph/text host
  capabilities/  api/ hooks/ components/ types.ts   # command palette
  runs/          api/ hooks/ components/ types.ts   # run list + live run view
sdk/                      # the locked SDK CORE — pure, no API calls, no feature UI
  contract/   events + workflow_json TS types (ONE source, mirrors backend)
  stream/     ONE AG-UI SSE client + json-patch reducer + useWorkflowStream
  graph/      React Flow adapter + lazy-3D loader
  render/     workflow_json → text
components/
  ui/          shadcn primitives (unchanged)
  shared/      reusable custom (not in shadcn): PanelHost, InteractionCard, GraphCanvas, LiveViewPanel
lib/           cross-cutting only: api client, auth, query, env, utils, user-management
```

**Rules:** `sdk/` = wire/state/graph engine (pure, testable, engine-agnostic). `features/*` = slices
that consume `sdk/` + `lib/api`. `components/ui` = shadcn. `components/shared` = custom reusables.
**Auth/settings/user-management are NOT moved** — they work; leave them where they are.

> `lib/sdk/` → `sdk/` is a mechanical move (self-contained, barrel-exported). Add a `@/sdk/*`
> tsconfig alias and update imports. Can be done as step 0 or deferred behind the alias.

## 2. Reuse map (keep / migrate / build / leave)

### KEEP as-is (A)
- `lib/sdk/contract/*`, `lib/sdk/stream/*` (reducer, json-patch, useWorkflowStream), `lib/sdk/render/*`,
  `lib/sdk/graph/{to-flow,lazy-3d}` → move to `sdk/`.
- `lib/api/{client,types,conversations,templates}.ts`, `lib/api-client.ts`.
- `lib/chat/{submit,events,sessions,types}.ts` → fold into `features/conversation/api`.
- `components/dashboard/chat/ChatMessage.tsx` + **all `parts/*`** (`InputRequiredCard`,
  `TaskProgressPanel`, `TaskStartedPart`, `TaskCompletedPart`, `ErrorPart`) → `features/conversation/components`.
- `components/ai-elements/*` (Conversation, Message, PromptInput, SpeechInput, Suggestion, Task).

### MIGRATE with fixes (B)
- `lib/sdk/capabilities/client.ts` → `features/capabilities/api`: expand `Capability` type to the real
  shape (`id, ref, kind, label, description, params[], invokable, requires_connection, status,
  connect{provider_ref, connection_type, deep_link}`); remove the stale "endpoint is a gap / return []"
  guard — **`GET /api/v1/capabilities` exists**.
- `lib/api/workflows.ts` → `features/workflow/api`: add the orchestration calls (create, getWorkflow,
  continue, edit, delete, getJob, getDeleteStatus); replace empty mock with real calls.
- `lib/sdk/contract/events.ts`: add envelope fields `ref_id, workflow_id, node_id, parent_id` and
  reconcile reducer node-status keying to backend `node_id`/`stepName` (so the graph highlights).
- `components/dashboard/chat/{LavyaChat,ChatComposer}.tsx`: generalize (props for chips/templates/
  render fn) → `features/conversation/components`.
- `lib/chat/mappers.ts`: extract a `mapPart` registry keyed by part `type`.

### BUILD new (C / missing)
- `components/shared/InteractionCard.tsx` — generalize `InputRequiredCard` to all gate kinds
  (`confirm | select | connect_ref | collect_input`).
- `components/shared/PanelHost.tsx` — renders `CUSTOM{open_panel}` via the panel registry +
  `fallback` (mirrors backend `PANEL_REGISTRY`: `workflow_graph`, `run_live`, `diff_view`).
- `features/workflow/components/GraphCanvas.tsx` — React Flow host using `sdk/graph/to-flow`.
- `features/runs/components/LiveRunView.tsx` — rebuilt from `RunMonitorView` *layout* (not its code)
  on real `useWorkflowStream` data. (Live KasmVNC `LiveViewPanel` lands with backend #11.)
- `sdk/graph/WorkflowGraph3D.tsx` — real impl once `react-force-graph-3d` + `three` are installed (lazy).

### LEAVE untouched (working)
- `lib/auth.ts`, `lib/api/user-management.ts`, `components/auth/*`, `components/settings/*`,
  the `(auth)` and user/account/settings routes.

### DELETE (throwaway mock)
- `lib/chat/mock-conversation.ts`, `components/runs/RunMonitorView.tsx` (after porting layout).

## 3. API contracts to integrate (all `/api/v1`, Bearer auth via existing client)

| Area | Calls | Notes |
|---|---|---|
| Auth | `POST /auth/login\|register\|refresh`, `GET /auth/me` | **Done** (NextAuth bridge) — no work. |
| Sessions | `GET/POST /conversations/sessions`, `GET .../{id}`, `GET .../{id}/messages`, `POST .../{id}/bind-workflow` | Session = stream channel. |
| **Stream** | **`GET /conversations/sessions/{id}/events`** (SSE) | THE single stream. `Last-Event-ID` = `seq`. Carries `RUN_*`/`STEP_*`/`TOOL_CALL_*`/`STATE_SNAPSHOT`/`STATE_DELTA`/`CUSTOM{open_panel,interaction}`. |
| HITL | `POST /conversations/sessions/{id}/submit {ref_id, interaction_id, value}` | Answers a gate → backend `continue`. |
| Workflow actions | `POST /workflow-orchestration/workflows` (202 → `{workflow_id, orchestration_job_id, status_url}`), `POST .../{id}/continue`, `POST .../{id}/edit {instruction}`, `DELETE .../{id}`, `GET .../{id}/delete/status` | The agent's tools — FE calls them directly in Phase 1. `edit` may 409 `WorkflowBusyError` (single-editor lock) → toast + read-only. |
| Workflow read | `GET /workflow-orchestration/workflows/{id}` → `{ ..., activeVersionId, version, workflowJson }` | Seeds graph/text before/without a live run. |
| Job status | `GET /workflow-orchestration/jobs/{id}`, `GET .../jobs/{id}/events` | Poll/audit fallback. |
| Capabilities | `GET /capabilities` → `CapabilityOut[]` | Command palette + connect status. |

**Shared-state mechanics:** `STATE_SNAPSHOT{snapshot}` = full `workflowJson` (camelCase); `STATE_DELTA
{delta:[RFC-6902 ops]}` applied incrementally by `sdk/stream` (hand-rolled applier is sufficient;
`fast-json-patch` optional). Reconnect = replay-then-tail from `seq`.

## 4. shadcn vs. custom split

- **From shadcn (present):** button, card, dialog, **command** (→ palette), tabs, sheet, sidebar, form,
  table, progress, tooltip, sonner, scroll-area, skeleton, badge.
- **Custom reusables (`components/shared`):** `GraphCanvas` (React Flow), `LiveViewPanel` (KasmVNC
  iframe, #11), `InteractionCard` (HITL gates), `PanelHost` (open_panel + fallback), `WorkflowTextView`.

## 5. Phase 1 — the create-and-watch loop (ordered build)

0. **Scaffold:** create `features/`, `sdk/`, `components/shared/`; add `@/sdk/*`, `@/features/*` aliases;
   move `lib/sdk/*` → `sdk/*`. Flip `NEXT_PUBLIC_USE_MOCK=false`.
1. **Contracts:** finalize `sdk/contract` (envelope fields + node-status keying); fix `Capability` type.
2. **Stream:** point `useWorkflowStream` at `GET /conversations/sessions/{id}/events`; verify
   snapshot+delta folding and `Last-Event-ID` resume against the real backend.
3. **conversation feature:** session bootstrap (create/get) + message history; chat view from reused
   `ChatMessage`/`parts`/`ai-elements`; `InteractionCard` wired to `/submit`.
4. **workflow feature:** composer → `POST /workflows` (with `session_id`); `GraphCanvas` + `WorkflowTextView`
   off the streamed `workflowJson`; action buttons for `continue`/`edit`/`delete` (+ 409 handling).
5. **capabilities feature:** `CommandPalette` (shadcn `command`) over `GET /capabilities`.
6. **runs feature:** `LiveRunView` route rendering the same stream (graph + timeline + `PanelHost`).

> Note: With the chat engine deferred, Phase 1's "chat" = composer + streamed assistant/progress
> frames + gates. Freeform conversational NL routing is a follow-up (un-defer the backend engine).

## 6. Verification

- `pnpm dev` against a local backend (`NEXT_PUBLIC_API_URL`), real auth.
- Create a workflow from the composer → confirm SSE opens on the session, `STATE_SNAPSHOT` renders the
  graph, `STATE_DELTA`s animate node status, and an `interaction` gate renders an `InteractionCard`
  that resolves via `/submit` and the run continues.
- Reconnect mid-run (drop network) → stream resumes from `Last-Event-ID` with no gap/dup.
- `edit` while another user edits → 409 surfaces as a toast, view stays read-only.
- `pnpm lint` + typecheck clean; no remaining imports from deleted mock modules.
