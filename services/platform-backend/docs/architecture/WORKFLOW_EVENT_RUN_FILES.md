# Workflow Event + Run Plane — File Reference

Per-file map of the run/event streaming implementation (the 7-table schema +
Valkey transport). Companion to `WORKFLOW_CHAT_STREAM_PLAN.md`.

Two modules, one theme: **state tables answer "where are we now"; activity-event
rows are history + catch-up; live delivery is best-effort pub/sub over a swappable
transport.** ✎ = new this work, ✱ = modified.

---

## `modules/workflow_event_service/` — the domain-event plane (NEW module)

Owns event persistence (authoring + run activity), the swappable live transport,
and the browser SSE endpoints. No outbox, no partitions, no workers.

```
workflow_event_service/
├── __init__.py                        public exports
├── constants.py                       topic names, event-type enums, replay filter
├── protocol.py                        WorkflowDomainEvent envelope + AG-UI adapter
├── identity.py                        opaque HMAC stream topics
├── transport.py                       EventTransportPort + in-proc/Valkey impls  ← "the bus"
├── gateway.py                         publish→transport + SSE read
├── service.py                         WorkflowEventService (publish/replay/purge)
├── ports.py                           WorkflowEventPublisherPort (producer seam)
├── router.py                          SSE endpoints + /runs/{id}/events catch-up
├── dependencies.py                    FastAPI dep wiring
├── workflow_event_module.py           module assembly + ownership-checked facade
├── models/
│   ├── workflow_activity_event.py     authoring/edit log rows
│   └── run_activity_event.py          per-run play-by-play rows
└── repositories/
    └── events.py                      append (per-scope sequence), replay, deletes
```

### `constants.py` ✎
- `WORKFLOW_DOMAIN_TOPIC`, `WORKFLOW_EVENT_NAME`, `WORKFLOW_CONNECTION_EVENT_NAME` — bus topic + AG-UI envelope names.
- `API_PREFIX` / `API_TAG` — routes mount under `/api/v1/workflow-orchestration`.
- `RunEventType` enum — run.started / run.step.started|finished|error / run.completed|failed|cancelled.
- `WorkflowActivityType` enum — authoring events (version.created, step.added/edited/removed, stage.changed, validation.*, hitl.answered).
- `LIVE_ONLY_EVENT_TYPES = {"hitl.asked"}` + `is_replayable()` — the rule that HITL **questions** stream live but are never replayed from DB (answers are history).

### `protocol.py` ✎
- `WorkflowDomainEvent` (pydantic) — the transport-agnostic event: ids, scope, event_type, per-scope `sequence`, timestamp, actor/session/tool-call origin, message, payload.
- `AGUIWorkflowEventAdapter` — wraps an event into the AG-UI `CUSTOM` envelope (`workflow.event`) and builds the `workflow.connection` hello frame. One envelope shape across chat + workflow planes.

### `identity.py` ✎
- `WorkflowStreamTopics(secret)` — turns a raw workflow/run id into an **opaque HMAC-signed** topic (`stream:wf:…` / `stream:rn:…`) so raw ids never leak onto the wire and topics are unforgeable without the secret.

### `transport.py` ✎ — **"the domain event bus" as a swappable adapter**
- `EventTransportPort` (Protocol) — `publish` / `subscribe` / `unsubscribe` / `active_count`; best-effort topic pub/sub.
- `InProcessEventTransport` — asyncio-queue fan-out; single process (dev/tests).
- `RedisEventTransport` — Valkey pub/sub (channel per topic); **the real multi-pod deployment**. Mirrors the chat plane's `RedisPubSubPublisher`.
- `SSEFormatter` — `data:`/keepalive framing.
- `build_event_transport(settings)` + registry — selected by `settings.workflow_event_backend` (memory|redis); swap to SQS/SNS/NATS = one new class.

### `gateway.py` ✱ (rewritten)
- `WorkflowLiveStreamGateway` — rides the transport both ways: `publish(event)` routes an envelope to its workflow + run topics; `run_stream_response` / `workflow_stream_response` subscribe to a topic and yield the SSE frame stream (hello → events → keepalives).

### `service.py` ✱ (rewritten)
- `WorkflowEventService.publish` — append the activity row (sequence assigned), then best-effort live fanout (a transport hiccup is logged, never raised — the row is the catch-up truth).
- `list_run_events` — the replayable catch-up read.
- `purge_run_events` / `purge_superseded_activity` — retention hooks.
- `LiveEventPublisher` (Protocol) — decouples the service from the concrete gateway.

### `ports.py` ✎
- `WorkflowEventPublisherPort` — the producer seam any module depends on to emit a domain event.

### `router.py` ✱
- `GET /workflows/{id}/stream`, `GET /runs/{id}/stream` — the two SSE endpoints (ownership-checked).
- `GET /runs/{id}/events` ✎ — the **catch-up read**: replayable events after a cursor as AG-UI envelopes + `latest_sequence` (HITL questions excluded).
- `RunEventsOut` — its response schema.

### `dependencies.py` ✎ / `workflow_event_module.py` ✱
- `EventStreamsDep` — injects the facade.
- `WorkflowEventServiceModule` — builds transport → gateway → service, exposes them on `app.state`, mounts the router. No workers.
- `WorkflowEventStreams` — ownership-checked facade: verifies workflow/run belongs to the caller's account (run check is raw SQL by table name, to avoid importing the execution module) before opening a stream or serving catch-up; `_row_to_event` maps a stored row back to an envelope.

### `models/workflow_activity_event.py` ✎
Authoring/edit log, event-wise rows, **per-workflow** sequence. Kept only for the draft + active version (retention deletes a superseded version's rows). Indexes: (workflow_id, sequence), (workflow_version_id).

### `models/run_activity_event.py` ✎
One run's play-by-play, event-wise rows, **per-run** sequence (the FE resume cursor). Dies with its run (deleted by run_id). Carries `origin_tool_call_id` for the chat bridge. Indexes: (run_id, sequence), (workflow_id).

### `repositories/events.py` ✎
- `append` — routes by `run_id`: run-scoped → `run_activity_event` (per-run MAX+1), else authoring → `workflow_activity_event` (per-workflow MAX+1), in one transaction.
- `list_run_events` / `list_workflow_activity` — ordered catch-up reads, live-only types filtered out.
- `delete_for_run` — run-scoped deletion.
- `delete_superseded_activity` — deletes authoring rows whose version is no longer draft/active (raw-SQL join on `workflow` pointers, bounded).

---

## `modules/workflow_execution_service/` — the Run control plane (MODIFIED)

Drives a run trigger→execute→complete and, on every frame, writes state
synchronously + publishes the domain event.

```
workflow_execution_service/
├── service.py                     ✱ run loop + sync state projection + event publish
├── constants.py                   ✱ + retention knobs (keep 50 / logs 20)
├── ports.py                       ✱ + RunEventReceipt + DomainEventPublisherPort
├── router.py                      ✱ run detail reads (result rename)
├── schemas.py                     ✱ WorkflowRunResult rename
├── models/
│   ├── workflow_run.py            ✱ + duration_ms, error_summary, latest_event_sequence
│   ├── workflow_run_result.py     ✎ renamed from workflow_run_metadata (timeline_json dropped)
│   └── workflow_run_step.py       ✎ per-run execution scoreboard (state truth)
├── repositories/
│   ├── runs.py                    ✱ run repo + result repo + retention queries
│   └── run_steps.py               ✎ scoreboard upsert + delete-by-run
├── adapters/
│   ├── domain_events.py           ✎ publisher adapter → event service + purge hooks
│   └── output_collector.py        ✱ writes outputs into workflow_run_result
├── workers/
│   └── run_retention_worker.py    ✎ the retention tick (runs are the unit)
└── workflow_execution_module.py   ✱ wiring (transport publisher, retention worker)
```

### `service.py` ✱
- `_emit` now runs three planes per frame: **(A)** state projection (`_project_run_state`, SYNC), **(B)** domain event publish (`_publish_domain_event`, returns a receipt), **(C)** chat push (only with a session).
- `_project_run_state` ✎ — the old bus-consumer projector moved into the producer path: upserts `workflow_run_step` + advances `workflow_run.latest_event_sequence`. State never depends on the event plane being healthy.
- `_frame_step_id` ✎ — resolves a stable step key (`node_id` or `stepName`).
- All `WorkflowRunMetadata` → `WorkflowRunResult`.

### `models/workflow_run_result.py` ✎
1:1 companion to `workflow_run`: inputs, artifact **references** (outputs_json), summary, error_json. `timeline_json` dropped (activity is event-wise rows now). Dies with its run via FK cascade.

### `models/workflow_run_step.py` ✎
Per-(run, step) scoreboard: status, timing, duration_ms, attempts, error. **Source of truth for "where is the run now"** — written synchronously, never folded from events. Definitions not duplicated (join from the version's workflow_json).

### `repositories/runs.py` ✱
- `WorkflowRunRepository` — CRUD + listing, plus retention: `list_prunable_run_ids(keep_per_workflow)` (ranks newest-first per workflow, returns only terminal runs past the window) and `delete_runs`.
- `WorkflowRunResultRepository` ✎ — create / get / update the result row.

### `repositories/run_steps.py` ✎
`upsert_status` (creates/updates a scoreboard row, computes duration) + `list_for_run` + `delete_for_run` (run-scoped retention).

### `adapters/domain_events.py` ✎
`DomainEventPublisherAdapter` — translates the execution module's kwargs into a `WorkflowDomainEvent`, calls the event service, returns a `RunEventReceipt`; also carries the retention purge hooks. Keeps the control plane from importing the event module directly.

### `ports.py` ✱
- `RunEventReceipt` ✎ — `{event_id, sequence}` returned from a publish so the producer can stamp state.
- `DomainEventPublisherPort` — `publish_run_event` (+ `purge_run_events`, `purge_superseded_activity`).

### `workers/run_retention_worker.py` ✎
The single retention tick (15-min loop). `run_once`: **(1)** run trim — delete whole runs past keep-50 (activity + steps + run row; result via cascade); **(2)** log trim — runs past keep-20 lose steps + activity but keep run+result; **(3)** authoring-activity trim for superseded versions. In-flight runs never touched; storage-prefix delete is a TODO for the real executor.

### `workflow_execution_module.py` ✱
Wires runs/results/steps repos, the `DomainEventPublisherAdapter`, and registers **two** workers now (command worker + `RunRetentionWorker`). The old bus-consumer projector registration is gone.

### others
- `constants.py` ✱ — `RUNS_KEEP_PER_WORKFLOW=50`, `RUN_LOGS_KEEP_PER_WORKFLOW=20`, `RETENTION_INTERVAL_SEC=900`.
- `output_collector.py` ✱, `schemas.py` ✱, `router.py` ✱ — the metadata→result rename.

---

## Cross-cutting

| File | Change |
|---|---|
| `common/redis_client.py` ✎ | Shared `create_redis_client(url, *, decode_responses, max_connections)` — the ONE place that builds `redis.asyncio` clients (URL from Settings, never inline). Adopted by the workflow transport, the Streams queue adapter, and the chat push publisher. |
| `core/config.py` ✱ | `workflow_event_backend` (memory\|redis), `workflow_event_redis_url`, `workflow_event_channel_prefix` |
| `common/ids.py` ✱ | id prefix `workflow_run_metadata`→`workflow_run_result` (`runres`) |
| `main.py` ✱ | registry comment (event module before execution) |
| `alembic/versions/b8e3d1c7f4a2_add_workflow_event_tables.py` ✎ | creates the 3 new tables, renames metadata→result (+constraints), drops timeline_json, adds 3 run columns. **Applied to dev Postgres.** |
| `tests/unit/test_workflow_event_service.py` ✱ | publish/sequence/replay-filter/transport-fanout/gateway-SSE |
| `tests/unit/test_workflow_execution_service.py` ✱ | + sync scoreboard projection + retention worker tests |
