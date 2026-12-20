# repkate-workflow-execution-engine

Java 21 · Temporal Java SDK. Two deployables, one repo:

- **engine** — the plan.v1 executor. A Temporal workflow worker: walks a compiled
  plan's steps in order, evaluates conditionals, resolves `{{$.path}}` tokens, and
  dispatches each step to the connector/agent services over HTTP inside a Temporal
  activity. Waits on signals for gates and session results. Holds no workflow
  semantics beyond plan.v1 — those are compiled once at publish time by the backend.
- **poller** — claims due rows from `poll_source` (`FOR UPDATE SKIP LOCKED`), fetches
  a page via the connector service, and calls `StartWorkflow` per record
  (`dedupeKey = record.id`, `REJECT_DUPLICATE`).

Design authority: `docs/architecture/16-workflow-execution-new-design-v1.md` in
`repkate-platform-backend` (§2 topology, §4 run start, §6 languages).

One jar; `REPKATE_ROLE=engine|poller|both` decides which beans start (`both` for local dev).

## Application architecture

```
src/main/java/com/repkate/execution/
│
├── Application.java              @SpringBootApplication; REPKATE_ROLE decides what starts
│
├── plan/                         ★ THE CONTRACT — pure. No Spring, no I/O, no clock.
│   ├── model/                      Plan · Op · ConditionalNode (sealed) · OnFailure
│   ├── PlanParser                  JSON → records; hand-written because the conditional
│   │                               tree is untagged, and a bad plan must fail HERE
│   ├── ConditionalEvaluator        decides whether an op runs
│   ├── ConditionOps                logic operators, ported from the backend's evaluate_condition
│   ├── TokenResolver               {{$.path}} — whole-value keeps its type, interpolated
│   │                               yields a string. Lookup + concat only.
│   ├── RunState · PathSyntax       inputs + op outputs; ONE path grammar
│   └── Values                      numeric equality across JSON's one number type and Java's six
│
├── workflow/                     the interpreter (engine role)
│   ├── RunWorkflow                 @WorkflowInterface — run · signals · status query
│   └── RunWorkflowImpl             ops in order; false conditional skips; route by executor.
│                                   logic + tokens resolve in-workflow (no dispatch);
│                                   sessions and gates are signal waits holding zero slots
│
├── activities/                   the only side effects
│   ├── ExecutionActivities         one interface: fetchPlan · executeStep · startSession
│   │                               · createInteraction
│   └── ExecutionActivitiesImpl     routing (2 lines) + idempotency key (runId:opId)
│
├── clients/                      outbound HTTP, virtual threads
│   ├── ExecutorPort                transport-agnostic; serves connector AND agent
│   ├── BackendPort                 plan · session · interaction
│   ├── *HttpClient                 @HttpExchange interfaces EXTENDING their port, so the
│   │                               ports stay free of HTTP vocabulary (swap = one class)
│   └── ExecutorError(s)            the ONE translation to Temporal retry behaviour
│
├── poller/                       (poller role)
│   ├── PollerLoop                  claim → fetch → one run per record → advance cursor
│   ├── PollSourceRepository        plain JDBC, SKIP LOCKED. The only table this service touches.
│   ├── RunLauncher                 StartWorkflow(run:{wf}:{dedupeKey}, REJECT_DUPLICATE)
│   ├── TenantInflight              fairness cap, counted by asking Temporal (no drifting counter)
│   └── PollSource · PollerProperties
│
├── config/                       TemporalConfig · WorkerConfig (concurrency knobs) ·
│                                 ClientsConfig · MetricsConfig (OTLP push) · *Properties
└── health/
    └── HealthServer              /health + /ready on the JDK's HttpServer — no servlet container

src/test/
├── plan/GoldenVectorTest             60 vectors: the plan.v1 semantics spec
├── workflow/RunWorkflowTest          branches · gate resume + timeout · session detach + skip
├── workflow/ReplayTest               replays a COMMITTED history — catches interpreter drift
├── poller/PollerLoopTest             cursor safety · backoff · tenant fairness
├── activities/ · clients/ · config/  routing · idempotency · retry mapping · binding
└── resources/plan-v1-vectors/        move to platform-backend once its compiler exists
    resources/replay/                 recorded history fixture

docs/poll-source-contract.sql     the table the backend must create
```

### Rules the tree encodes

1. **`plan/` is sacred** — pure functions, no Spring, no I/O, no clock. It is this
   repo's half of the plan.v1 contract; `GoldenVectorTest` is its only judge.
2. **Workflow code contains zero HTTP** (Temporal determinism) — every side effect is
   an activity, every activity does exactly one thing, idempotently.
3. **One DB table, raw JDBC** — `poll_source` only. A second table here means
   something leaked across the service boundary.
4. **Routing is data, not code** — `op.executor` stamped at publish; no
   `if (provider == …)` anywhere.
5. **Error kinds drive retries** — `ExecutorErrors` is the single translation from
   the executor contract to Temporal retry machinery.
6. **Dynamic by construction** — ONE workflow class interprets every user workflow as
   data. New workflows/connectors/agents = zero engine change. Only a new step *type*
   is engine code, shipped behind `Workflow.getVersion()` and re-recorded in `ReplayTest`.
7. **Files never travel as bytes** — an attachment goes to object storage and the
   step output carries the key. Outputs stay small because of that, not because the
   engine polices them.

### What is built

```
✓ plan/ + 60 golden vectors        ✓ interpreter + replay fixture
✓ activities + routing             ✓ clients (ports + @HttpExchange + retry mapping)
✓ poller + tenant fairness         ✓ health probes · OTLP metrics
```

Blocked on other services — every outbound call has a client and no server yet:

```
poll_source table            backend migration (docs/poll-source-contract.sql)
GET  .../plan                backend: nothing produces plan.v1 yet
POST /internal/sessions      backend: engine can ask for a session; nothing answers
POST /internal/interactions  backend: same for gates
/v1/execute · /v1/poll       connector service — not built
```

Not done: run events for the live UI (deferred), session-kind validation at parse,
a smoke test against a real Temporal + Postgres.

## Running it

```
REPKATE_ROLE=engine|poller|both     which half starts (both = local dev)
TEMPORAL_ADDRESS                    default localhost:7233
CONNECTOR_SERVICE_URL / AGENT_SERVICE_URL / BACKEND_URL
DATABASE_URL                        poller only; the engine holds no state
HEALTH_PORT                         default 8080
METRICS_ENABLED / OTLP_ENDPOINT / OTLP_AUTH    push to Grafana Cloud
```

### Probes

```
/health   the process is alive
/ready    every role this container claims to run is actually running
```

**Point BOTH the liveness and readiness probes at `/ready`.** A worker routes no
traffic, so readiness alone would leave a container that cannot reach Temporal sitting
in service forever. `/ready` returns 503 with the failing role named
(`not ready: engine-worker`), which is also what makes a Temporal outage legible
instead of a crash loop — the process stays up and says why.

Served by the JDK's `HttpServer`, not a servlet container: this is a worker, so
shipping Tomcat to answer two paths would cost ~10MB and ~25MB of heap for nothing.

## Files and step outputs

A step's output is recorded in Temporal history verbatim, and history has hard caps
(2MB per payload, 50MB per run) that **terminate** a run rather than degrade it. So
the split is:

```
step output      small JSON, lives in history
files            MinIO; the output carries the KEY, never the bytes
```

The engine needs no object-store client for this — an attachment key is just a
string travelling through the output map. Producing and reading files is the
connector service's and session containers' job.

### Layout

```
{bucket}/{account_id}/{workflow_id}/{run_id}/{kind}/{name}

kind = artifact   files the user cares about — a downloaded return, a recording.
                  Referenced from case_event, so workflows-as-app can find them.
       payload    machinery — parked step data. Safe to delete with run retention.
```

Account first, so per-tenant lifecycle rules, deletion and prefix-scoped access all
work. The `kind` segment exists because the two have different lifetimes: without
it, a retention sweep that clears payloads also deletes the customer's invoice.
