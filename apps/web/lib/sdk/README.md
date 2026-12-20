# `lib/sdk` — RepKate Frontend SDK

The client half of the live workflow experience. It consumes the backend's typed
**event stream** + **`workflow_json` shared state** and renders three synchronized
views off one document: **chat** (Vercel AI SDK), the **live graph** (React Flow 2D
/ lazy 3D), and **text**.

> Decision record + rationale + bundle policy: **[`docs/FRONTEND_SDK.md`](../../docs/FRONTEND_SDK.md)**.

## Layout
| Folder | Responsibility |
|---|---|
| `contract/` | `WorkflowJson` types + the typed `WorkflowEvent` stream (mirrors the backend contract) |
| `stream/` | SSE → events → state: `useWorkflowStream` hook, the pure `reduce`r, and the JSON-Patch applier |
| `graph/` | `workflowToFlow` (→ React Flow nodes/edges + live status) and the lazy 3D loader |
| `capabilities/` | command-palette catalog client (`fetchCapabilities`/`filterCapabilities`) |
| `render/` | `workflowToText` — the JSON↔text view |

## Usage sketch
```tsx
import { useWorkflowStream, workflowToFlow } from "@/lib/sdk"

const { workflowJson, nodeStatuses, lifecycle } = useWorkflowStream({
  url: `/api/jobs/${jobId}/stream`,
})
const { nodes, edges } = workflowToFlow(workflowJson, nodeStatuses)
// <ReactFlow nodes={nodes} edges={edges} />  +  AI SDK useChat() for the chat panel
```

## To add when these land (kept out of the initial bundle)
- `fast-json-patch` — swap in for full RFC-6902 (the inline applier covers the common ops).
- `react-force-graph-3d` + `three` — real 3D view (the lazy loader already gates it).
- Backend gaps this depends on: SSE replay-then-tail endpoint, `seq`+step-tagged events,
  `STATE_SNAPSHOT`/`STATE_DELTA` (composer streaming), `/capabilities` endpoint.
