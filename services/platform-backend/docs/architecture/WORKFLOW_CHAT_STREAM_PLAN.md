# Workflow, Chat, Run, And Event Streaming Architecture

> **V1 implementation note (2026-07-02).** The event plane is implemented in
> `modules/workflow_event_service` with ONE deliberate deviation from this doc:
> **no `event_outbox` table / outbox worker**. Producers write the activity row
> and fan out via the `EventTransportPort` (the "domain event bus" as a swappable
> adapter): `RedisEventTransport` (Valkey pub/sub) in prod, `InProcessEventTransport`
> for dev/tests, selected by `settings.workflow_event_backend`. The SAME transport
> backs the producer fanout AND the SSE gateway subscribe, so with >1 pod the run
> can execute on pod A while the browser's SSE socket is held by pod B and still
> receive events. Swap to SQS/SNS/NATS = one new adapter, no producer/gateway
> change. Delivery is best-effort pub/sub (not durable); the activity tables are
> the catch-up source of truth, so a lost live frame is recovered by
> `GET /runs/{id}/events`, never re-driven. Final tables (no
> partitions; runs are the retention unit): `workflow`, `workflow_version`,
> `workflow_activity_event` (draft+active only), `workflow_run`,
> `workflow_run_result`, `workflow_run_step` (state truth), `run_activity_event`
> (dies with its run). HITL questions (`hitl.asked`) are live-stream-only and
> never replayed from DB; answers are history. Retention: keep last 50 runs
> (whole-run delete), detailed logs for last 20, superseded-version activity
> purged (see `RunRetentionWorker`).

## Goal

- Build a Replit/Lovable/Manus-style workflow builder.
- Support chat-driven workflow creation/editing.
- Support workflow/run pages without chat.
- Support live workflow/run progress.
- Support HITL questions and approvals.
- Support multiple users viewing the same workflow.
- Keep chat private per user/thread while workflow state stays shared.

## Core Product Model

- Chat and workflow are separate domains.
- Chat is private to a user/chat thread.
- Workflow and runs are shared product state.
- Workflow state must not depend on chat being open.
- Chat can control workflow through tools, but workflow remains the source of truth.

```text
User A chat thread ─┐
                    ├── tools/actions ───┐
User B chat thread ─┘                     │
                                          v
                                  Shared workflow_id
                                  versions / draft / runs
```

## Chosen Framework Direction

- Chat FE:
  - CopilotKit React
  - AG-UI protocol
- Chat BE:
  - PydanticAI AG-UI adapter
  - FastAPI
- Workflow execution:
  - LangGraph
- Workflow canvas/editor:
  - React Flow / `@xyflow/react`
- Workflow/run product state:
  - Custom workflow/run service
  - Postgres
  - Transactional outbox
  - Redis Pub/Sub or similar live fanout
- Browser workflow/run stream:
  - FastAPI `StreamingResponse` SSE for V1
  - `sse-starlette` is optional, not required

## Why CopilotKit For Chat

- CopilotKit is AG-UI-native.
- It integrates cleanly with PydanticAI AG-UI.
- It handles chat streaming, tool calls, custom events, and agent runs.
- It is the single frontend chat framework for this MVP.

## Why React Flow For Workflow UI

- React Flow provides the interactive workflow canvas.
- It supports:
  - Custom nodes
  - Custom edges
  - Images/icons inside nodes
  - Drag/drop
  - Handles/ports
  - Pan/zoom
  - Selection
  - Animated edges
  - Grouping/subflows
  - Save/restore
  - Workflow editor templates
- React Flow does not own backend workflow logic.
- Our product layer owns versioning, locks, event streams, permissions, and execution.

```text
Workflow page

  ┌──────────────────────────────────────────────┐
  │ Progress stepper: Setup -> Compose -> Run    │
  └──────────────────────────────────────────────┘

  ┌──────────────────────────────────────────────┐
  │ React Flow canvas                            │
  │                                              │
  │  [Login node] -> [Fetch node] -> [Gate node] │
  │                                              │
  └──────────────────────────────────────────────┘
```

## Stream Decision

- Use two domain streams when both are needed:
  - Chat stream
  - Workflow/run stream
- Chat stream handles:
  - Assistant messages
  - Tool calls
  - Chat-specific HITL
  - Temporary tool progress
- Workflow/run stream handles:
  - Workflow state
  - Editor updates
  - Locks
  - Run progress
  - Shared workflow/run events
- If chat and workflow panel are both open, two streams are acceptable.
- If chat is closed, workflow/run still works through its own stream.

```text
User browser / workspace

  Chat UI                         Side panel / workflow UI
     |                                      |
     | chat stream                          | workflow/run stream
     v                                      v
  Chat API / AG-UI                  Workflow/Run Stream API
     |                                      |
     | tool calls                           | filtered live events
     v                                      v
  Chat engine  ----------------->  Workflow service / run service
                       writes/starts        |
                                            v
                                  Shared workflow event pipeline
```

## Frontend Ownership

- A top-level workspace/provider owns stream lifecycle.
- Individual UI components should not create random streams independently.
- Frontend should merge active streams into one local event bus.
- Chat, side panel, workflow editor, and run detail subscribe to that local bus.
- Components receive already-filtered state/events from the workspace layer.

```text
Chat stream events
Workflow stream events
Run stream events
        |
        v
Frontend Workspace Event Bus
        |
        +-- Chat UI
        +-- Side panel router
        +-- Workflow editor
        +-- Run detail
        +-- HITL widgets
```

## Frontend Main Cases

- Workflow with chat:
  - Load workflow snapshot.
  - Show active workflow by default.
  - Open workflow stream if live/editing updates are needed.
  - Start chat stream only when user sends a message.
- Workflow without chat:
  - Load workflow snapshot.
  - Open workflow stream only if live updates are needed.
  - No chat stream.
- Run with chat:
  - User asks chat to show a run.
  - Chat/tool resolves `run_id`.
  - Side panel opens run detail.
  - Run snapshot loads.
  - Run stream opens if run is active or paused.
- Run without chat:
  - Load run snapshot.
  - Open run stream only if live updates are needed.
  - No chat stream.

## Side Panel Modules

- Side panel connects based on the module it is showing.
- Supported modules:
  - Active workflow view
  - Draft workflow editor
  - All runs list
  - Specific run detail
  - HITL/question view
  - History/version view
- Workflow editor uses workflow stream.
- Run detail uses run stream.
- History view can use snapshot only.
- All-runs list can use snapshot or polling for V1.
- Chat can request a side-panel switch.
- Side panel should then load real state from workflow/run APIs.

## Chat Tool Bridging

- When chat calls a workflow tool, chat subscribes to workflow/run events only during that tool call.
- Chat tool subscription filters by:
  - `run_id`
  - `tool_call_id`
  - `origin_chat_thread_id`
  - `user_id` or `session_id`
- Chat must not filter only by `workflow_id`.
- Tool subscription closes when:
  - Tool completes
  - Tool fails
  - Tool pauses for HITL
  - Client disconnects

```text
User A chat thread: chat_A

  User says "create workflow"
        |
        v
  Chat engine starts tool_call_id=tool_123
        |
        v
  Tool creates run_id=run_456 for workflow_id=wf_999
        |
        v
  Workflow publishes events:
    workflow_id=wf_999
    run_id=run_456
    origin_chat_thread_id=chat_A
    origin_tool_call_id=tool_123
        |
        +--> Chat stream projection
        |      accepts only run_456 + tool_123 + chat_A
        |
        +--> Side panel projection
               accepts wf_999/run_456 if user has permission

User B chat thread does not receive User A tool events.
```

## Backend Event Pipeline

- Workflow/run services create domain events.
- Domain events are persisted first in Postgres.
- The same DB transaction also writes an outbox row.
- Outbox workers publish/process events after commit.
- Internal event processing is domain-level, not workflow-level or run-level.
- Live browser streams are workflow/run/chat-level and are only active while users are connected.
- Live stream fanout is not the source of truth.

```text
                    ┌────────────────────────┐
                    │ Workflow / Run Engine  │
                    └───────────┬────────────┘
                                │ domain event
                                v
                    ┌────────────────────────┐
                    │ Postgres Transaction   │
                    │ - workflow/run event   │
                    │ - state projection     │
                    │ - event_outbox row     │
                    └───────────┬────────────┘
                                │ commit
                                v
                    ┌────────────────────────┐
                    │ Outbox Publisher       │
                    │ batch + retry + lock   │
                    └───────────┬────────────┘
                                │ publish/process
                                v
                    ┌────────────────────────┐
                    │ workflow.events        │
                    │ domain event bus       │
                    └───────────┬────────────┘
                                │
          ┌─────────────────────┼──────────────────────┐
          v                     v                      v
   DB/Audit/Metrics       Notification Worker     Live Stream Gateway
   durable workers        email/slack/in-app      active UI fanout only
                                                        │
                                                        v
                                             workflow/run/chat live topics
```

Important distinction:

```text
Domain event bus
  few topics, backend-to-backend, always available

Live stream gateway
  many possible topics, backend-to-browser, active only while users watch
```

## Internal Domain Event Bus

- Use one shared physical bus infrastructure.
- Keep logical topics domain-level.
- Do not create one internal bus per account, workflow, or run.
- Every event carries routing fields:
  - `account_id`
  - `workflow_id`
  - `workflow_version_id`
  - `run_id`
  - `user_id`
  - `event_type`

Recommended V1 domain topic:

```text
workflow.events
```

Possible later sharded topics:

```text
workflow.events.shard.0
workflow.events.shard.1
workflow.events.shard.N

partition key = hash(account_id)
```

Backend consumers subscribe once to the domain stream and filter/process by event fields:

```text
workflow.events
        │
        ├── DB/outbox processor
        ├── notification worker
        ├── audit worker
        ├── metrics worker
        └── live stream gateway
```

Do not do this for internal durable processing:

```text
workflow.events:{workflow_id}
run.events:{run_id}
```

Those keys are good for live UI fanout, but too fragmented for the internal event backbone.

## Live Stream Gateway

- Browser connections are managed by API/live gateway instances.
- Browser never connects directly to Redis, NATS, Kafka, or internal bus.
- The live gateway subscribes/publishes only for active pages.
- Live topics are workflow/run/chat scoped.
- Live topics are not durable queues.
- Workflow IDs and run IDs are globally unique.
- Account ID is derived from workflow/run lookup for auth, audit, partitioning, and billing.
- Actual stream topic IDs must be opaque signed/encrypted combinations, not raw workflow/run/user IDs.

Logical stream identity:

```text
workflow:{workflow_id}
run:{run_id}
chat:{user_id}:{workflow_id}
```

Actual stream topic format:

```text
stream:{kind}:{opaque_signed_token}
```

Kind prefixes:

```text
wf = workflow stream
rn = run stream
ch = chat stream
```

Example:

```text
logical: workflow:wf_acc1_01hxyz
actual:  stream:wf:W1r5dX43d5xqJf4SsdNcdp6Kqkdb2R0a
```

Meaning:

```text
workflow stream = shared workflow state/events
run stream      = one execution instance
chat stream     = one user has one chat per workflow
```

Live delivery flow:

```text
Browser opens workflow page
        │
        ├── fetch snapshot from Postgres/API
        └── open SSE/WebSocket:
            /api/workflows/{workflow_id}/stream
                    │
                    v
            Live Stream Gateway
                    │
                    v
            topic stream:wf:{opaque_signed_workflow_token}

Browser opens run detail
        │
        ├── fetch run snapshot/events from Postgres/API
        └── open SSE/WebSocket:
            /api/runs/{run_id}/stream
                    │
                    v
            Live Stream Gateway
                    │
                    v
            topic stream:rn:{opaque_signed_run_token}
```

When the browser closes the page, becomes idle, or the run completes:

```text
Browser disconnects
        │
        v
API closes SSE/WebSocket
        │
        v
Live gateway unsubscribes from topic
        │
        v
No per-run/per-workflow live connection remains
```

## Multi-Instance Event Flow

- No important state should live only in one app instance memory.
- Any app instance can create workflow/run events.
- Any worker instance can process outbox rows.
- Any API instance can hold the browser stream.
- Shared Postgres and shared Redis/live fanout connect them.

```text
App instance A runs workflow
        │
        v
Postgres transaction commits event + outbox
        │
        v
Outbox worker instance C publishes live event
        │
        v
Redis Pub/Sub / live fanout layer
        │
        v
API instance B has user's SSE connection
        │
        v
Browser receives event
```

Worker locking:

```sql
SELECT *
FROM event_outbox
WHERE status = 'pending'
ORDER BY created_at
LIMIT 100
FOR UPDATE SKIP LOCKED;
```

This lets multiple worker instances process safely without double-claiming the same outbox row.

## Load Assumptions

Current planning estimate:

```text
100 users creating workflows / 60 min
500 users watching live runs / 60 min
each active run emits 30-50 events / min
```

Worst-case calculation if 500 live runs are active at once:

```text
500 runs * 50 events/min = 25,000 events/min
25,000 events/min / 60 = ~417 events/sec
```

Redis Pub/Sub is acceptable for this live fanout load when:

- Postgres remains the durable source of truth.
- Redis is only live delivery.
- Payloads are small.
- Slow clients are disconnected or backpressured.
- Frontend batches high-frequency rendering where needed.

Main expected bottlenecks:

- Browser SSE/WebSocket connection count.
- Postgres insert/index design.
- Event payload size.
- Frontend re-render frequency.
- Slow subscribers.

Recommended V1/V2 stack for this load:

```text
Postgres event tables + transactional outbox
        │
        v
Outbox workers
        │
        v
Redis Pub/Sub live fanout
        │
        v
FastAPI SSE or Centrifugo live gateway
        │
        v
Frontend user event stream hooks
```

## Backend Subscribers

- Event/outbox writer:
  - Saves the event and outbox row in Postgres.
  - This happens before live publish.
- Snapshot projector:
  - Updates current workflow/run state.
  - Makes initial page load fast.
- Live stream gateway:
  - Pushes events to active SSE clients.
  - Does nothing when no clients are connected.
- Notification subscriber:
  - Sends email/slack/webhook if rules match.
  - Should be durable/retryable.
- Audit/logging subscriber:
  - Records audit and analytics data.
- Chat bridge subscriber:
  - Active only during a matching tool call.

## Simple V1 Backend Flow

- Always write DB.
- Write `event_outbox` in the same DB transaction.
- Outbox worker publishes to Redis live fanout after commit.
- Live gateway checks if any active connections exist.
- If yes, push to connected SSE streams.
- If no, ignore for live fanout.
- Frontend always fetches DB snapshot first.
- Frontend dedupes events by unique `event_id`.

```text
Page opens
  -> GET workflow/run snapshot from DB
  -> connect stream
  -> receive live events
  -> ignore duplicates by event_id

Stream disconnects
  -> close stream
  -> refetch latest snapshot
  -> reconnect if still needed
```

## Redis / Live Fanout Choice

- V1 can use Redis Pub/Sub because DB is source of truth.
- Redis Streams are not required if reconnect is handled by DB snapshot.
- NATS, Kafka, SQS, or Centrifugo can be considered later behind the same adapter interfaces.
- Centrifugo is useful if we want a dedicated realtime server with channels, presence, and connection management.
- Redis is simpler for current FastAPI backend because we keep auth/filtering/business logic in our API.
- Redis Pub/Sub is for live delivery, not durable event history.

## Active Stream Lifecycle

- Redis/live fanout infrastructure exists all the time.
- Individual user subscriptions open only when needed.
- Producers always save to DB.
- Outbox workers publish live events after DB commit.
- Stream fanout only pushes when users are connected.

Open stream when:

- Chat run is active.
- Workflow editor/live panel is visible.
- Active/paused run detail is visible.
- HITL is pending and visible.

Close stream when:

- Panel closes.
- Tab is hidden or user is idle.
- Run completes.
- Tool call ends.
- Network goes offline.
- Client disconnects.

## Workflow Event Envelope

- Internal DB/mock-table events stay workflow-shaped.
- Frontend-facing workflow/run streams send AG-UI `CUSTOM` envelopes.
- This keeps the browser event parser consistent while keeping backend state clean.

```json
{
  "event_id": "evt_123",
  "account_id": "acc_1",
  "workflow_id": "wf_123",
  "workflow_version_id": "wv_2",
  "run_id": "run_456",
  "event_type": "run.node.started",
  "sequence": 42,
  "timestamp": "2026-07-01T12:00:00Z",
  "actor_user_id": "user_1",
  "origin_chat_thread_id": "chat_abc",
  "origin_tool_call_id": "tool_xyz",
  "payload": {
    "node_id": "approval_gate",
    "status": "started"
  }
}
```

Frontend stream envelope:

```json
{
  "type": "CUSTOM",
  "name": "workflow.event",
  "value": {
    "event_id": "evt_123",
    "event_type": "run.step.started",
    "workflow_id": "wf_123",
    "run_id": "run_456",
    "sequence": 42,
    "payload": {
      "step_id": "approval_gate",
      "status": "started"
    }
  }
}
```

## Data Model

- Keep backend table names workflow-specific.
- Use compact state tables for fast UI reads.
- Use append-only event tables for timeline, audit, logs, and debugging.
- Partition only high-growth event tables at first.

```text
Workflow
  ├── Versions
  │     ├── draft
  │     ├── active
  │     └── archived history
  │
  └── Runs
        ├── Run summary
        ├── Run steps
        └── Run events/logs
```

## Required Tables

### `workflows`

- Main workflow entity.
- Stable parent record.
- Not partitioned.

Suggested fields:

- `id`
- `account_id`
- `name`
- `description`
- `active_version_id`
- `draft_version_id`
- `status`
- `created_by`
- `created_at`
- `updated_at`

### `workflow_versions`

- Stores active, draft, and historical workflow definitions.
- The workflow graph/config lives here.
- Not partitioned.

Suggested fields:

- `id`
- `workflow_id`
- `account_id`
- `version_number`
- `status`: `draft | active | archived`
- `definition_json`
- `source_version_id`
- `created_by`
- `created_at`
- `published_at`
- `archived_at`

### `workflow_runs`

- One row per workflow execution.
- Compact run summary/current state.
- Powers all-runs list, current run, last 10-20 runs, and run summary views.
- Not partitioned initially.

Suggested fields:

- `id`
- `account_id`
- `workflow_id`
- `workflow_version_id`
- `status`: `queued | running | paused | completed | failed | cancelled`
- `started_by`
- `started_at`
- `completed_at`
- `duration_ms`
- `summary_json`
- `error_summary`
- `latest_event_sequence`
- `created_at`
- `updated_at`

Recommended indexes:

- `(account_id, workflow_id, started_at desc)`
- `(account_id, status)`
- `(account_id, started_at desc)`

### `workflow_run_steps`

- Latest/current/final status per step in a run.
- This is not history.
- It is the fast state table for the run detail UI and React Flow status rendering.
- Not partitioned initially.

Suggested fields:

- `id`
- `account_id`
- `run_id`
- `workflow_id`
- `workflow_version_id`
- `step_id`
- `step_key`
- `step_label`
- `step_type`
- `status`: `pending | running | waiting | completed | failed | skipped`
- `started_at`
- `completed_at`
- `duration_ms`
- `attempt_count`
- `input_summary_json`
- `output_summary_json`
- `error_summary`
- `last_event_id`
- `created_at`
- `updated_at`

Example:

```text
Log in to GST Portal       completed
Fetch GSTR-2B statement    completed
Save file to Drive         waiting_setup
Approval gate              pending_approval
```

### `workflow_events`

- Append-only workflow-level event table.
- Used for workflow lifecycle, audit, versioning, and editor changes.
- Partitioned by time, for example monthly.
- Does not store detailed run logs.

Example event types:

- `workflow.created`
- `workflow.draft.created`
- `workflow.updated`
- `workflow.lock.acquired`
- `workflow.lock.released`
- `workflow.version.published`
- `workflow.archived`

Suggested fields:

- `id`
- `account_id`
- `workflow_id`
- `workflow_version_id`
- `event_type`
- `sequence`
- `actor_user_id`
- `payload_json`
- `created_at`

Recommended indexes:

- `(account_id, workflow_id, sequence)`
- `(account_id, workflow_id, created_at)`
- `(account_id, event_type, created_at)`

### `workflow_run_events`

- Append-only detailed run timeline/log table.
- Used for execution history, logs, HITL timeline, progress, retries, errors, audit, and debugging.
- Partitioned by time, for example monthly.
- This is the table expected to grow the most.

Example event types:

- `run.started`
- `run.step.started`
- `run.step.progress`
- `run.step.completed`
- `run.hitl.pending`
- `run.hitl.answered`
- `run.log.info`
- `run.log.warning`
- `run.failed`
- `run.completed`

Suggested fields:

- `id`
- `account_id`
- `workflow_id`
- `workflow_version_id`
- `run_id`
- `step_id`
- `event_type`
- `sequence`
- `actor_user_id`
- `origin_chat_thread_id`
- `origin_tool_call_id`
- `payload_json`
- `created_at`

Recommended indexes:

- `(account_id, run_id, sequence)`
- `(account_id, workflow_id, created_at)`
- `(account_id, run_id, created_at)`
- `(origin_chat_thread_id, origin_tool_call_id)`

### `event_outbox`

- Reliable delivery table for events that need async processing.
- Written in the same transaction as `workflow_events` or `workflow_run_events`.
- Processed by one or more outbox worker instances.
- Enables retry without losing events if Redis, notification services, or workers are down.
- Not the user-facing event history; it is operational delivery state.

Suggested fields:

- `id`
- `account_id`
- `source_event_table`: `workflow_events | workflow_run_events`
- `source_event_id`
- `event_type`
- `topic_hint`
- `payload_json`
- `status`: `pending | processing | processed | failed`
- `attempt_count`
- `last_error`
- `available_at`
- `locked_by`
- `locked_at`
- `processed_at`
- `created_at`
- `updated_at`

Recommended indexes:

- `(status, available_at, created_at)`
- `(account_id, status, created_at)`
- `(source_event_table, source_event_id)`

Worker claim pattern:

```sql
SELECT *
FROM event_outbox
WHERE status = 'pending'
  AND available_at <= now()
ORDER BY created_at
LIMIT 100
FOR UPDATE SKIP LOCKED;
```

### `workflow_locks`

- Edit lock table for V1.
- Prevents multiple users from editing the same draft at once.
- Not partitioned.

Suggested fields:

- `workflow_id`
- `workflow_version_id`
- `account_id`
- `locked_by_user_id`
- `locked_by_session_id`
- `locked_at`
- `expires_at`
- `last_heartbeat_at`

## State Tables vs Event Tables

- State tables are optimized for app reads:
  - `workflows`
  - `workflow_versions`
  - `workflow_runs`
  - `workflow_run_steps`
  - `workflow_locks`
- Event tables are optimized for timelines, audit, debug, and live stream publication:
  - `workflow_events`
  - `workflow_run_events`
- Delivery tables are optimized for reliable async processing:
  - `event_outbox`
- The normal UI should not rebuild state by scanning event tables.
- The normal UI should load state tables first, then apply live events.

```text
workflow_run_steps = current scoreboard
workflow_run_events = play-by-play timeline
```

## Partitioning And Archiving

- Partition high-growth event tables:
  - `workflow_events`
  - `workflow_run_events`
- Partition by `created_at`, probably monthly for V1.
- Keep `event_outbox` short-lived and clean processed rows after a retention window.
- Keep current state tables hot and compact.
- Keep run summaries in `workflow_runs` even after detailed events are archived.
- Archive old completed-run events later by detaching/exporting old partitions.

Recommended retention model:

- Hot event partitions:
  - 30-90 days depending product need.
- Archived event partitions:
  - Stored in cheaper storage or archive tables.
- Run summary:
  - Keep in `workflow_runs` for long-term listing/reporting.
- Run step summary:
  - Keep in `workflow_run_steps` for quick old run detail summary.

Archive flow:

```text
Old monthly partition
        |
        v
Export/detach to archive storage
        |
        v
Keep workflow_runs + workflow_run_steps hot
        |
        v
Load detailed timeline from archive only when needed
```

## Versioning

- Use one stable `workflow_id`.
- Workflow has:
  - One active version
  - Optional one draft version
  - Multiple historical versions
- Opening workflow shows active version.
- Editing workflow opens existing draft or creates draft from active.
- Running workflow uses active version.
- Run detail shows the exact immutable version used by that run.

Lifecycle:

```text
create -> draft v1 -> publish -> active v1

active v1 -> edit -> draft v2 -> publish -> active v2
history: v1
```

## Chat Scope

- Keep chat at workflow level, not per version.
- Tool calls must explicitly target:
  - Active
  - Draft
  - Run
  - History version
- This keeps UX simple while making actions version-aware.

## Multi-User Editing

- Chats are separate per user/thread.
- Workflow is shared.
- For V1, use an edit lock.
- Only one user/session can edit the draft at a time.
- Other users see read-only state.
- All mutations must check the same lock:
  - Chat tool mutations
  - Side-panel API mutations
- Also use optimistic version checks.

```text
User A acquires draft lock
        |
        v
User A can edit draft

User B opens same workflow
        |
        v
Read-only view + "User A is editing"
```

## HITL

- HITL can be triggered by workflow/run events.
- Chat HITL should happen inside the chat thread when the tool is active.
- Side panel can also show pending question/approval state.
- HITL event types can include:
  - `hitl.question.pending`
  - `hitl.answer.submitted`
  - `hitl.approval.pending`
  - `hitl.approval.completed`
- Resume should target the exact run/question/tool context.

## Security

- Internal workflow event bus is backend-only.
- Workers/services publish to internal bus.
- API stream endpoints subscribe internally.
- Browser connects only to authenticated API streams.
- Every stream checks:
  - Auth
  - Account
  - Workflow/run permissions
  - Event filtering
- Browser never connects directly to Redis/NATS/internal bus.

## Final Direction

- Use CopilotKit + AG-UI for chat.
- Use PydanticAI AG-UI adapter for backend chat engine.
- Use LangGraph for workflow execution.
- Use React Flow for workflow editor/run canvas.
- Use Postgres as source of truth for workflow state, run state, and events.
- Use Postgres transactional outbox for reliable event processing.
- Use Redis Pub/Sub or similar live bus for live fanout.
- Use FastAPI SSE stream endpoints for browser live workflow/run events.
- Use frontend workspace event bus to route active events into the right UI modules.
- Keep workflow/run live state independent from chat.

## Current MVP Mapping

- Backend protocol:
  - `workflow_event_protocol.py` defines the persisted domain event shape and the AG-UI custom-event adapter.
  - `workflow_identity.py` defines global workflow/run/chat logical identities and generates opaque signed live stream topic IDs.
  - Internal code works with workflow domain events.
  - Browser streams receive AG-UI `CUSTOM` envelopes.
- Backend domain event bus:
  - `domain_event_bus.py` contains the in-memory MVP outbox, domain bus, and outbox publisher.
  - This mirrors the planned Postgres `event_outbox` plus `workflow.events` pipeline.
- Backend live stream gateway:
  - `realtime_stream.py` contains reusable topic fanout logic.
  - Today it is in-memory for MVP speed.
  - Later it can be backed by Redis, NATS, or Centrifugo without changing workflow UI components.
- Backend runtime:
  - `workflow_runtime.py` owns the `FlowEventBus -> store -> outbox -> workflow.events -> live gateway` pipeline.
  - It routes live events to workflow, run, and chat topics.
  - It is registered as a sink on `FlowEventBus`.
  - Any LangGraph/mock workflow event published to `FlowEventBus` is applied to workflow state, written to the MVP outbox, published to the domain bus, and streamed to connected clients.
- Backend store:
  - `workflow_store.py` is still in-memory, but it is shaped like the planned tables.
  - It scopes snapshots, run logs, and domain events by globally unique `workflow_id`; account metadata is derived from workflow lookup.
  - It applies events to current projections.
  - It does not own stream transport.
- Backend facade:
  - `workflow_mvp.py` is the small MVP entry point for both chat-triggered workflow tools and normal UI-triggered runs.
  - The mock workflow can remain here/inside `langgraph_workflow.py`; the runtime and stream classes are reusable.
- Frontend stream reader:
  - `use-agui-custom-event-stream.ts` is the generic AG-UI custom-event SSE reader.
  - `use-user-event-stream.ts` is the generic user-facing event stream wrapper.
  - Workflow, run, and future event pages use the same hook with different URLs and event names.
  - `workspace-event-bus.ts` lets one stream publish to multiple local UI subscribers.
- Frontend consumers:
  - Chat can keep using CopilotKit/AG-UI.
  - Side panels subscribe to the user event stream and filter/render only the events they need.
  - A run detail panel can use the run-specific stream route without changing the hook logic.
