# Scheduler Service Decision V1

Status: accepted  
Date: 2026-06-17

## Decision

Repkate V1 will keep schedules in PostgreSQL and run stateless scheduler
workers that poll a bounded, indexed due set. A worker claims due rows with
`FOR UPDATE SKIP LOCKED`, atomically advances each schedule, and inserts one
transactional-outbox row per emitted occurrence. A separate outbox publisher
uses `QueuePort` to publish idempotent workflow-invocation trigger events.

Scheduler Service creates trigger events only. Workflow Invocation Service
consumes those events and remains the only owner of invocation intake and run
creation. Valkey/Redis Streams is transport, not schedule truth.

APScheduler is not the distributed owner of schedules or jobs. V1 may use its
`CronTrigger` only as an isolated calendar calculator behind Repkate-owned
DST and misfire semantics.

## Context and requirements

The design must support hundreds of thousands to millions of user schedules,
multiple scheduler workers, durable create/update/pause/resume/cancel
operations, and at-least-once transport without creating duplicate workflow
runs. Repkate already uses PostgreSQL as durable truth and QueuePort backed
by Valkey/Redis Streams as transport.

Important boundaries:

- no process-local timer per user schedule;
- no schedule stored only in Redis/Valkey;
- no direct workflow execution in Scheduler Service;
- no transaction spanning PostgreSQL and QueuePort;
- deterministic occurrence identity must survive worker and broker retries.

## Options evaluated

### APScheduler with a persistent data store

APScheduler 4 separates tasks, schedules, and jobs. Its production guidance
requires a persistent data store and a shared event broker when multiple
schedulers coordinate. It supports schedule acquisition leases, misfire grace
times, coalescing, and cleanup. These are useful reference semantics.

It is not selected as V1 ownership because it would introduce a parallel
schedule/job schema beside Repkate's product schedule records and would make
APScheduler's job lifecycle the coordination center. Repkate needs the
atomic boundary to be schedule advancement plus its own invocation outbox,
not schedule advancement plus an APScheduler job. The currently installed
4.x API is also a pre-final release line.

Source: [APScheduler user guide](https://apscheduler.readthedocs.io/en/master/userguide.html)
and [APScheduler migration notes](https://apscheduler.readthedocs.io/en/master/migration.html).

### PostgreSQL due-row polling with `FOR UPDATE SKIP LOCKED`

PostgreSQL documents `SKIP LOCKED` as unsuitable for general-purpose
consistent reads but appropriate for avoiding contention among multiple
consumers of a queue-like table. That is exactly the due-schedule claim use
case. Workers can claim disjoint batches without a leader or cluster-wide
application lock.

This option is selected because the due cursor, schedule state, occurrence
deduplication, and outbox insertion can commit in one database transaction.
The polling query is bounded and ordered by `next_fire_at`, backed by a partial
index over active schedules. Polling cost scales with due work rather than a
full table scan.

Source: [PostgreSQL `SELECT` locking clause](https://www.postgresql.org/docs/18/sql-select.html).

### Redis/Valkey delayed scheduling

Sorted sets efficiently order unique members by score, so a timestamp-scored
set can act as a delay index. Redis Streams consumer groups are a good fit for
transport and retryable consumption.

This option is not selected as durable ownership. Keeping schedule state in
PostgreSQL and due state in Redis creates a dual-write/update/cancel problem.
Keeping schedules only in Redis violates the durable-truth requirement. V1
therefore uses Streams after the PostgreSQL outbox boundary only.

Sources: [Redis sorted sets](https://redis.io/docs/latest/develop/data-types/sorted-sets)
and [Redis Streams](https://redis.io/docs/latest/develop/use-cases/streaming/).

### Temporal Schedules

Temporal Schedules provide first-class pause, update, backfill, catch-up
windows, overlap policies, time zones, and durable workflow starts. They are a
strong future option if Repkate adopts Temporal as its durable execution
platform.

They are not selected for V1 because adding Temporal only for scheduling
introduces another durable control plane and overlaps Workflow Invocation
Service's existing ownership of workflow starts and run records.

Source: [Temporal Schedule documentation](https://docs.temporal.io/schedule).

### Quartz-style clustered scheduling

Quartz JDBC JobStore demonstrates shared-database trigger acquisition,
failover, and one-node-per-fire behavior. Its documentation also states that a
cluster-wide lock can degrade as nodes are added and recommends partitioning
when scaling thousands of short-running jobs.

The pattern validates database coordination, but Quartz itself is not selected
because it adds a JVM scheduler stack and a second job model. Repkate takes
the row-claiming principle without the Quartz runtime.

Source: [Quartz clustered JDBC JobStore](https://www.quartz-scheduler.org/documentation/quartz-2.3.0/configuration/ConfigJDBCJobStoreClustering.html).

### Managed/cloud schedulers

Managed schedulers are future adapters when vendor coupling is acceptable.
AWS EventBridge Scheduler supports millions of schedules and timezone-aware
cron, but delivery remains at least once and its API becomes an external
product-state control plane. Google Cloud Scheduler is also at least once and
its current per-region job quota is far below Repkate's target scale.

Sources: [AWS EventBridge Scheduler quotas](https://docs.aws.amazon.com/general/latest/gr/eventbridgescheduler.html),
[AWS schedule types and DST](https://docs.aws.amazon.com/scheduler/latest/UserGuide/schedule-types.html),
[Google Cloud Scheduler overview](https://docs.cloud.google.com/scheduler/docs/overview),
and [Google Cloud Scheduler quotas](https://docs.cloud.google.com/scheduler/quotas).

## V1 data and transaction model

### Schedule

Each schedule stores:

- compact prefixed `id` in `String(80)`;
- `account_id` and `workflow_installation_id` in `String(80)`;
- five-field cron expression and IANA timezone;
- UTC `next_fire_at` and `last_fire_at` timestamps;
- status: `active`, `paused`, or `canceled`;
- misfire policy: `skip`, `fire_once`, or `catch_up`;
- bounded `catch_up_limit`;
- optional `input_json`;
- audit timestamps.

`next_fire_at` is the earliest unprocessed intended occurrence. API operations
lock the row before mutation so they serialize with due claiming.

### Claim transaction

One transaction:

1. reads database time;
2. selects a bounded batch where status is active and `next_fire_at <= now`;
3. orders by `next_fire_at, id` and locks with `FOR UPDATE SKIP LOCKED`;
4. applies the schedule's misfire policy;
5. inserts uniquely keyed outbox rows for emitted occurrences;
6. advances `next_fire_at` to the first future occurrence;
7. updates `last_fire_at` to the latest emitted occurrence;
8. commits.

The unique occurrence key is:

```text
sched:<schedule_id>:<occurrence_unix_seconds>
```

Five-field cron has minute precision, so Unix seconds plus schedule ID uniquely
identifies an intended occurrence and remains under the 80-character compact
key budget.

### Outbox publication

Publishers claim pending outbox rows with `FOR UPDATE SKIP LOCKED`, assign a
bounded database lease, publish a typed trigger to the workflow-invocation
stream through QueuePort, and mark the row published. Expired leases are
reclaimable. PostgreSQL and QueuePort cannot commit atomically. If a publisher
crashes after publish and before marking the row, the row is retried with the
same deterministic idempotency key. QueuePort deduplication and the Workflow
Invocation Service's durable `(account_id, idempotency_key)` unique constraint
make the retry harmless.

An occurrence committed to the outbox is immutable and remains deliverable
even if the schedule is paused, updated, or canceled afterward. Those
operations affect only occurrences that have not yet crossed the claim
transaction boundary.

## Time, clock skew, DST, and misfires

- Due eligibility uses PostgreSQL time, avoiding disagreement between worker
  clocks. Application clocks are not authoritative for claiming.
- Cron is evaluated in the configured IANA timezone. Persisted occurrence and
  cursor timestamps are UTC.
- A non-existent local wall time during spring-forward is skipped.
- A repeated local wall time during fall-back fires once, at the first
  occurrence. This matches AWS EventBridge Scheduler's documented behavior and
  avoids an accidental duplicate business action.
- `skip`: emit no missed occurrence and move directly to the next future time.
- `fire_once`: emit one event for the oldest pending occurrence, drop the rest,
  and move to the next future time.
- `catch_up`: emit chronological missed occurrences up to `catch_up_limit`,
  drop additional backlog, and move to the next future time.
- Pause preserves history but resume recomputes from current database time, so
  paused time never becomes implicit catch-up backlog.

## Scale and operations

The first index is a partial B-tree on `(next_fire_at, id)` for active rows.
Workers use small configurable claim batches and poll intervals. Empty polls
touch only the leading index range. A thundering herd is reduced by worker
jitter; correctness does not depend on jitter.

At higher scale, measure due-query latency, rows claimed per second, outbox
age, publish failures, and invocation lag. If one table/index becomes the
bottleneck, shard by a stable schedule bucket or account hash while preserving
the same transaction and idempotency contracts. Sharding is an operational
optimization, not a V1 semantic change.

Outbox retention must be managed after publication. Alert on old pending rows
and schedules whose `next_fire_at` remains overdue.

## Consequences

Positive:

- one durable source of truth;
- horizontal poller and publisher scaling without a leader;
- explicit, testable race and DST behavior;
- no lost occurrence between cursor advancement and queue publication;
- invocation and run creation remain in their existing service boundary.

Costs:

- polling and outbox cleanup require operational monitoring;
- delivery is at least once, so idempotency remains mandatory end to end;
- cron calculation occurs while schedule rows are locked and must stay bounded;
- future extreme scale may require table partitioning or sharded pollers.

## Rejected V1 behavior

- APScheduler persistent store as product schedule truth;
- one APScheduler job or process timer per user schedule;
- Redis sorted-set schedule ownership;
- direct run creation by Scheduler Service;
- publishing to QueuePort before a durable cursor/outbox commit;
- minute-tick idempotency keys based on worker wall-clock time.
