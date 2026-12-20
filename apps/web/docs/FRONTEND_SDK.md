# Frontend SDK — Live Workflow Experience (locked tech stack)

> **Status: LOCKED.** This is the single source of truth for the frontend streaming +
> visualization stack. Code lives under `lib/sdk/` (see [SDK folder shape](#sdk-folder-shape));
> this doc is the decision record + build spec the web app builds against.

---

## TL;DR
One FE SDK layer consumes the backend's **typed event stream + `workflow_json` shared state**
(over SSE) and renders **three synchronized views off one state document**: the **chat** stream,
the **live workflow graph**, and a **plain-text** representation. Built on the **hybrid** engine —
**Vercel AI SDK** for chat/transport (native to Next, already installed) + the **AG-UI
state-sync model** (snapshot + RFC-6902 JSON-Patch deltas) for the live `workflow_json` graph.
Heavy 3D is **lazy-loaded only**, so it never touches the initial bundle.

---

## What it is
The backend runs the workflow build (and later the run) server-side and emits progress as **one
ordered, typed event stream** plus a **shared `workflow_json` state document**. This SDK is the
client half: it subscribes to that stream, maintains the state document, and exposes hooks +
adapters so the app can render any of:

- **Chat panel** — conversational processing + where the user types (NL + commands).
- **Live graph** — `workflow_json` rendered as a node graph, animating as the build/run advances.
- **Text view** — the same workflow rendered as human-readable prose (toggle with the JSON/graph).

All three are **views of one state**, so they stay in sync automatically.

---

## The locked stack
| Layer | Pick | Status | Weight / load |
|---|---|---|---|
| Base | **Next.js 15** (App Router) + **React 19** | ✅ installed (`next` 15.5.19, `react` 19.1.0) | — |
| Chat transport | **Vercel AI SDK** (`ai` v6 + `@ai-sdk/anthropic`) — `useChat` over the conversation SSE | ✅ installed (`ai` ^6.0.208) | light, tree-shakeable; always on |
| Shared state | **AG-UI state model** (`STATE_SNAPSHOT` + `STATE_DELTA`) implemented via **`fast-json-patch`** (RFC-6902); optional `@ag-ui/*` typed events | ➕ to add (`fast-json-patch`, ~3KB) | tiny; always on |
| 2D graph (PRIMARY, editable) | **React Flow** (`@xyflow/react`) | ✅ installed (`@xyflow/react` ^12) | ~50–100KB; always on |
| 3D graph (OPT-IN) | **`react-force-graph-3d`** (Three.js / WebGL, purpose-built node graph) | ➕ to add | **heavy** (Three.js ~150KB+ gzip) → **lazy only** |
| Decorative 3D (OPTIONAL) | **Spline** (`@splinetool/react`) — only for hand-crafted scenes, **not** the data graph | ➕ only if needed | heavy → lazy only |

**Engine choice = hybrid.** Vercel AI SDK owns the chat/transport (native to Next, already in the
repo); the AG-UI snapshot/JSON-Patch model owns the `workflow_json` document that drives the graph.
We do **not** adopt CopilotKit's full runtime — we implement the state-sync pattern directly so the
chat stays on the AI SDK we already use. (Pure AG-UI/CopilotKit remains a future option if we ever
want a single end-to-end protocol.)

---

## Where we use it
| Surface | Route(s) | What the SDK provides |
|---|---|---|
| **Build session** (chat + graph sidebar) | `app/(dashboard)` | chat stream (AI SDK) + live graph (React Flow over `workflow_json` deltas); user waits for the run, like Claude Code |
| **Run session** (live execution) | `app/(run-view)` | same graph + chat, fed by the run's event stream (per-step progress; V2 handler) |
| **Both creation entry points** | chat *and* button | both open the **same** session surface (chat panel + progress-graph sidebar) |
| **Command palette** (fin.ai-style) | composer input anywhere | capability suggestions surfaced as the user types (backend `/capabilities` + suggestion events) |
| **JSON ↔ text toggle** | session surface | both views render the one shared `workflow_json` state |
| **Post-build editing** | session surface | edit via graph nodes (structured) **or** chat (NL → refine) — both reach the backend edit command |

---

## Why (rationale)
- **One stream → many views.** The backend produces progress once; chat / 2D graph / 3D graph /
  text are all renderers of the same event stream + state document. No duplicate pipelines.
- **AG-UI shared-state IS the live-graph mechanism.** `STATE_SNAPSHOT` + JSON-Patch `STATE_DELTA`
  is exactly how a mutating `workflow_json` syncs to the UI — the graph just re-renders on deltas.
- **AI SDK is native to Next and already installed** — lowest-friction, best ergonomics for the
  chat/streaming half; no new bet for the part we already ship.
- **Bundle discipline.** Three.js is the only heavy dependency and is **never** in the initial
  bundle — the 3D view is a lazy `next/dynamic({ ssr:false })` import loaded only when opened.
- **Consolidation.** The backend currently has two ad-hoc event vocabularies (conversation parts +
  orchestration parts); standardizing on one typed stream + state model collapses them to one
  wire format and one FE client.
- **Reversible + backend-agnostic.** The backend stays engine-agnostic (Temporal-portable); these
  FE-lib choices sit behind the SDK boundary and can be swapped without touching the backend.

---

## SDK folder shape
Code lands under `lib/sdk/` (built in a follow-up; this is the target shape):

```
lib/sdk/
  contract/      # event + workflow_json TYPES mirroring the backend contract (the shared vocabulary)
  stream/        # AI SDK (useChat) + AG-UI state client: applies STATE_SNAPSHOT/DELTA via
                 #   fast-json-patch; exposes useWorkflowStream() (chat + live workflow_json + status)
  graph/         # React Flow adapter (workflow_json -> nodes/edges + live status overlay) +
                 #   lazy loader for the 3D (react-force-graph-3d) view
  capabilities/  # command-palette client (fetch + filter capabilities; surface as user types)
  render/        # workflow_json -> human-readable text (JSON<->text toggle); deterministic, uses
                 #   step/substep name/label fields
```

---

## Bundle / load policy
- **Three.js never in the initial bundle** — `react-force-graph-3d` is imported via
  `next/dynamic(() => import(...), { ssr: false, loading: <Spinner/> })`, only when the 3D tab opens.
- **2D React Flow is the default** graph view (light, editable) — covers node-edit without 3D.
- **AI SDK + `fast-json-patch`** are small + tree-shakeable → the streaming/state engine adds ~nothing.
- **Route-level code-split** — the session route loads the graph bundle; dashboard/landing stay light.
- Render chat + graph as **client components**; keep static shell as RSC.

---

## Backend contract this depends on
The SDK assumes the backend exposes (some are existing, some are gaps tracked backend-side):
- An **SSE stream per job/run** with **replay-then-tail** (`Last-Event-ID` / `seq` cursor).
- Events tagged with a monotonic **`seq`** + **step/substep ref** (so events map to graph nodes).
- A **`STATE_SNAPSHOT`** of `workflow_json` + **`STATE_DELTA`** (JSON-Patch) as it changes
  (requires the composer to **stream** partial `workflow_json`).
- A **`/capabilities`** endpoint (catalog) + structured suggestions for the palette.
- Per-step **execution** progress for the run view (V2 sandbox handler).

---

## Out of scope / follow-ups
- Actual `lib/sdk/**` code scaffolding (next step).
- Installing new deps (`fast-json-patch`, `three` + `react-force-graph-3d`, optional `@ag-ui/*`,
  optional `@splinetool/react`).
- The backend gaps above (composer streaming, `/capabilities`, json→text, SSE endpoint, V2 handler).
- Pure AG-UI/CopilotKit migration (only if we later want one end-to-end protocol).
