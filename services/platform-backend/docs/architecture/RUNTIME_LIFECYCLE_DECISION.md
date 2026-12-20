# Runtime Lifecycle Decision — Long-lived containers, deferred teardown

**Date:** 2026-06-15  
**Status:** DECIDED  
**Participants:** User, Architecture

## Summary

We are **building for long-lived, persistent account runtimes** in V1 (one container per account, runs up, stays up). Ephemeral teardown / idle reaper logic is **deferred to V2** because the queue-based dispatch design cleanly separates "how work reaches the container" from "when the container is alive," making the switch painless later.

## The design constraint

- User provides credentials and portal sessions to Repkate once.
- Websites block new IPs and new browsers without warning → we must maintain **stable identity** (profile + fingerprint + IP) per account + portal.
- Agent must pause for human input (OTP) and resume without losing session.
- We cannot ask the user to log in again or solve CAPTCHAs.

## Decision: Long-lived container per account

| | **Details** |
|---|---|
| **What** | One runtime container per account, started on first run, stays running indefinitely. |
| **Where it lives** | On the provisioner's VM (Docker, for now). |
| **Identity** | Account profile (cookies, localStorage, fingerprint) is stored on container disk and persisted to durable storage after each run. Stable egress IP is bound to the account. |
| **Work dispatch** | All runs for the account are published as events to `runtime:{account}:jobs` queue; the container's consumer loop picks them up, executes, and emits result events to `runtime:events`. |
| **Lifecycle** | Container is born on first run; never torn down (in V1). Idle timeout / resource reclaim is **out of scope for V1**. |

## Why this is easy to defer

The architecture already separates concerns:

```
Queue dispatch     (how work reaches container)    = event-driven, immutable
                                                     stays the same forever

Container status   (when the container is alive)   = provisioner concern
                                                     completely independent
```

The `RuntimeMasterWorker.route_run()` method already implements a **routing policy** that decides what to do based on `AccountRuntime.status`:

```python
_ROUTING_POLICY: dict[RuntimeStatus, _RoutingAction] = {
    READY:   ASSIGN,        # container up → dispatch event only
    RUNNING: ASSIGN_BUSY,   # container busy → queue event, it'll dequeue later
    STOPPED: ENSURE,        # container down → wake it
    ...
}
```

**Today:** containers start in `READY`, stay there, we never call `STOPPED`. Routing always takes the `ASSIGN` path.

**Later (V2):** we flip to on-demand:
- Add an **idle reaper** that calls the implemented `stop_runtime()` adapter after N minutes idle.
- Runtimes transition to `STOPPED` after idle timeout.
- Routing triggers `ENSURE` → spins up container on demand.
- **Zero changes** to the queue dispatch or the consumer loop on the container.

## The insurance policy

Even while the container is long-lived:

**After every run**, snapshot the account's profile to durable storage via:
```python
StorageService.store_artifact(
    account_id=account_id,
    artifact_type="profile_snapshot",
    object_key=f"profiles/{account_id}/{portal_name}",
    file_content=profile_tarball,
    ...
)
```

This costs almost nothing now (one tarball write per run), but **eliminates migration work later**:
- If a container crashes or is deleted, the latest profile is already in durable storage.
- When we flip to ephemeral containers (V2), the `RESTORING_PROFILE` step reads from this store — no changes needed, it already works.
- No "we built profiles on-disk, now we have to extract them" headache.

## What gets built (V1)

1. **Provisioner** — `DockerRuntimeProvisioner.ensure_runtime()` brings up a persistent container for an account.
2. **Consumer loop** — runtime's `claim → handle → ack` loop listens to `runtime:{account}:jobs`, executes `RunAssigned` events.
3. **Profile snapshot** — after each run, tarball the container's profile and store it via `StorageService`.
4. **Idle timeout** (infrastructure, not code) — ops/Kubernetes can enforce pod restart/eviction limits; not our concern yet.

## What is deferred (V2)

1. **Idle reaper** — background job that calls `stop_runtime()` for idle-timeout runtimes.
2. **Ephemeral container provisioning** — shrink the default container to bare minimum, rely on re-provisioning per run.
3. **Egress IP affinity** — ensure the same IP is used on container restart (sticky IP pool).

## Trade-offs

| | **V1 (now)** | **V2 (later)** |
|---|---|---|
| **Memory (at rest)** | One container per account, always on → higher idle cost | Ephemeral + reaper → zero idle per account |
| **Startup latency** | Zero (container pre-warm) | ~5–30 sec per run (new container) |
| **Session freshness** | Cookies/localStorage persist in live memory | Restored from snapshot + auto re-login |
| **Ops complexity** | Monitor/patch one long-lived runtime per account | Orchestrate transient runtimes, manage reaper |

This is a **deliberate product choice**: trade off idle RAM now for simplicity. Users get seamless experience; ops gets predictable footprint once adoption stabilizes.

## Migration path (from V1 → V2)

1. Ensure profile snapshot is working (cost: 1 tarball write/run).
2. Implement idle reaper + `stop_runtime()` logic.
3. Flip `STOPPED` → `ENSURE` in routing policy.
4. Shrink default container size.
5. **Done** — no changes to queue dispatch, reducer, or consumer contracts.

## Open questions (for later)

1. **Egress IP affinity:** datacenter proxy (cheaper, sometimes flagged) vs residential proxy (pricier, less blocking). **Default:** per-portal config, not global.
2. **Profile format:** tarball? tar.gz? Which profile dirs to snapshot? **Default:** full `/root/.cache`, `/root/.local` + DB of stored cookies (indexed by domain).
3. **Per-account concurrency:** can one account run 3 workflows in parallel (faster, more RAM) or serialized one-at-a-time (cheaper, simpler)? **Default:** serialized per account in V1.

## References

- `control_plane/service.py` — `route_run()`, `_ROUTING_POLICY`
- `control_plane/ports.py` — `RuntimeProvisionerPort`
- `workflow_runtime_monitoring_service/adapters/docker.py` — Docker provisioner
- `storage/service.py` — `store_artifact()` (used for profile snapshot)
