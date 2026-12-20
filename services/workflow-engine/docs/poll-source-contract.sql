-- poll_source — the SQL contract between the backend and the poller.
--
-- The BACKEND owns this migration; the poller only reads and updates rows. That
-- boundary is deliberate: it means the poller needs no claim API, and the backend
-- needs no knowledge of how polling works. The table shape IS the interface.
--
-- Rows are written by the Activator at publish (one per `poll` trigger), and
-- upserted on republish so an existing cursor SURVIVES — resetting it would
-- re-fetch history, which dedupeKey makes harmless but wasteful, and losing it
-- silently is how 300 prospects get contacted twice.

CREATE TABLE poll_source (
    id                 text PRIMARY KEY,
    account_id         text        NOT NULL,
    workflow_id        text        NOT NULL,
    -- Pinned at publish: a poll starts the version it was configured for, never
    -- whatever happens to be live when it fires.
    workflow_version_id text       NOT NULL,

    -- What to fetch. `capability_ref` is passed straight to the connector
    -- service, which decides how to page it — the poller never knows the provider.
    capability_ref     text        NOT NULL,
    connection_id      text,

    -- Where we got to. Opaque to the poller: a page token for one provider, a
    -- timestamp for another.
    cursor             text,

    -- Cadence. Per-row so intervals become client-level configuration later
    -- without touching code.
    interval_sec       integer     NOT NULL DEFAULT 900,
    next_poll_at       timestamptz NOT NULL DEFAULT now(),
    -- Most polls find nothing; this drives backoff so quiet sources go quiet.
    consecutive_empty  integer     NOT NULL DEFAULT 0,

    -- How a record becomes a run.
    dedupe_key_path    text        NOT NULL DEFAULT 'id',
    case_key_path      text,

    status             text        NOT NULL DEFAULT 'active',  -- active | paused
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now()
);

-- The claim query orders by next_poll_at and filters on status, so this index is
-- what keeps it from scanning every source as the table grows.
CREATE INDEX poll_source_due_idx
    ON poll_source (next_poll_at)
    WHERE status = 'active';

-- One poll source per workflow trigger, so republish upserts rather than
-- accumulating duplicates that would poll the same provider N times.
CREATE UNIQUE INDEX poll_source_workflow_capability_idx
    ON poll_source (workflow_id, capability_ref);
