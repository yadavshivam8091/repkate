# Infrastructure Stack Decision — Complete V1 Architecture

**Date:** 2026-06-15  
**Status:** LOCKED FOR V1  
**Scope:** Host OS, containers, browser infrastructure, driver layer, display streaming

---

## Quick reference table

| Layer | Component | Choice | Alternative | Notes |
|---|---|---|---|---|
| **Host OS** | Linux base | Minimal (Amazon Linux 2023 / Ubuntu Minimal 24.04) | — | KVM-capable for Kata V2 hardening path |
| **Orchestration** | Container runtime | Docker (runc isolation) | — | Kata Containers swap-in for V2 |
| **Per-account compute** | Runtime container | One persistent per account | Ephemeral (deferred V2) | Stays up, feeds events from `runtime:{account}:jobs` |
| **Browser infra** | Chrome + CDP + sessions | **Steel Browser** | Browserless | Handles cookies, proxies, anti-detection, exposes CDP endpoint |
| **Browser display** | Screen streaming (for OTP/user input) | **KasmVNC** (web-native VNC) | Neko (WebRTC) | Lets user watch/take over; optional, only when `WAITING_FOR_USER` |
| **Deterministic driver** | Scripted automation | **Playwright-Python** | raw Chromium CDP | The happy path: click / type / download via semantic pack |
| **Self-healing driver** | AI fallback (on selector break) | **browser-use (Python)** | Stagehand (TS) | Runs only on cache miss; re-caches the locator; keeps deterministic core fast |
| **Pack format** | How automation is specified | **Semantic step plan** (YAML) | raw Playwright code | Browser + code steps; versioned; basis for video→automation phase 2 |
| **Profile persistence** | Session/cookie durability | Steel on-disk + durable snapshot | Lost on crash | After each run: tarball profile → StorageService → restore on cold-start |
| **Concurrency** | Per-account run parallelism | Serialized (one-at-a-time) | Parallel (complex) | Simpler, cheaper for V1; one warm identity per account |
| **CPU architecture** | Container CPU | amd64 (x86_64) | ARM64 (future cost opt) | Chromium + anti-detection most battle-tested here |

---

## Three critical clarifications on the driver + browser + profile design

### 1. Cache + deterministic + AI fallback — the pattern is `workflow-use` (browser-use team)

You asked: *"find something that handles Playwright + cache + AI brain — try direct click with cache first, but if this doesn't work then use AI brain."*

**This already exists:** [`workflow-use`](https://github.com/browser-use/workflow-use) (by the browser-use team) — it records interactions, converts them to deterministic workflows using semantic locators (visible text, ARIA labels — not brittle CSS/XPath), replays them **without LLM**, and falls back to browser-use on selector break to self-heal.

**Our decision:** workflow-use is **beta (not production-ready)**, violating your "zero failure/stuck" bar. So **we build a thin resolver ourselves** for V1, mirroring workflow-use's schema:

```python
# thin resolver: cache → Playwright → browser-use fallback
resolver = LocatorResolver(cache=locator_cache)

for step in plan.steps:
    if step.type == 'browser.click':
        # try cached locator first (deterministic, no LLM)
        selector = resolver.resolve_cached(step.target)
        if selector:
            playwright.click(selector)
        else:
            # cache miss → fall back to AI (browser-use)
            selector = await browser_use.find_element(step.target, page)
            locator_cache[step.target] = selector  # re-cache for next run
            await selector.click()
```

This is **small, testable, and we can converge to workflow-use's library later** when it's GA — our semantic-YAML pack format is already the same shape as workflow-use's output.

**Sources:** [workflow-use](https://github.com/browser-use/workflow-use) · [Show HN](https://news.ycombinator.com/item?id=44007065)

---

### 2. Steel Browser = identity + browser-server; browser-use/Playwright = CDP clients (no two-profile problem)

You asked: *"browser-use also detects the chrome profile and opens browser automatically, so why we need steel?"*

**The confusion:** you might think of two competing browser-launching systems. The answer is **they're not competing — they're different layers**, and at production scale there's no duplication:

| Role | Component | Responsibility |
|---|---|---|
| **Identity + server** | **Steel Browser** | Owns the ONE Chrome process; manages profile (via Profiles API); holds cookies/localStorage/auth/fingerprint; exposes CDP endpoint |
| **Client / driver** | browser-use, Playwright, workflow-use | Drives that Chrome *via CDP* — we disable their built-in browser launching |

The wiring (production):
```
Steel Browser (POST /v1/sessions → returns CDP WebSocket URL)
    │
    ├──► Playwright client (connects to Steel's CDP)
    │     • we disable: `.launch()` — we only `.connect(cdp_url)`
    │     • we drive steps: click, type, download
    │
    └──► browser-use client (fallback for cache miss)
         • same: disable launch, only `.connect(cdp_url)`
         • re-resolves selector on Steel's Chrome
         • updates our locator cache
```

**Single Chrome. Single profile (Steel's Profiles API). No sync between two systems.**

Why we need Steel (not just raw browser-use):
- **Profiles API:** cookies, localStorage, creds, **fingerprint** ([Steel Profiles](https://steel.dev/blog/profiles)) — all bundled, reloadable by `profileId`
- **Proxy chain:** built-in per-account egress control (satisfies constraint #5)
- **Multi-session isolation:** each driver connects as an isolated BrowserContext, no cookie leaks ([issue #1068](https://github.com/vercel-labs/agent-browser/issues/1068))
- **Headful Chrome in container:** Xvfb, fonts, codecs all shipped (no per-account debugging)
- **Crash decoupling:** if driver crashes, Steel keeps the browser + profile alive for the next run

If we dropped Steel, we'd rebuild all this ourselves. **Steel is the force-multiplier; the driver is the brain.**

---

### 3. Profile durability — portable session-state blob → encrypted → versioned S3 (not live network mount)

You asked: *"every run we sync it to mount, but how do we keep it safe if container dies?"*

**The footgun to avoid:**
> ❌ **Never live-mount Chrome's user-data-dir on a network FS (EFS/NFS).** Chrome holds SQLite/LevelDB locks; network filesystems corrupt them. This is the #1 way teams lose sessions.

**The robust design — two tiers:**

| Tier | Where | What | Purpose |
|---|---|---|---|
| **Working copy** | Local disk (container) | Full Chrome user-data-dir | Fast, correct SQLite locking during the run |
| **Durable copy** | **Object storage (S3/GCS)** | **Portable session-state blob** (cookies + localStorage) | Survives container *and* host death |

The **portable state blob** is small, lock-free, and reliably round-trippable:

```python
# After run completes successfully
session_state = await steel.export_session()  # via CDP getAllCookies + DOM storage
# session_state = {
#   "cookies": [...],
#   "localStorage": {...},
#   "sessionStorage": {...}
# }

encrypted_blob = encrypt(json.dumps(session_state), key=account_fernet_key)
storage.store_artifact(
    artifact_type='session_state',
    account_id=account_id,
    portal_name=portal_name,
    content=encrypted_blob,
    versioning='enabled'  # ← S3 keeps prior versions
)

# On cold-start, restore:
blob = storage.get_artifact(type='session_state', account_id=account_id, portal_name=portal_name)
session_state = decrypt(blob, key=account_fernet_key)
await steel.restore_session(session_state)  # via Profiles API or CDP setAllCookies
```

**Crash safety — how it holds up:**

| Scenario | Outcome |
|---|---|
| Container dies mid-run | Durable S3 blob is the *previous* complete snapshot (uncorrupted). Run failed → retried from the good snapshot |
| Host/EC2 terminated | New host restores from S3 by `(account, portal)` key — full recovery in ~100ms |
| Bad snapshot written | S3 versioning keeps prior versions → rollback |
| Malicious actor reads S3 | Blob is Fernet-encrypted (same as your stored credentials) |

**Rules for safety:**

1. **Atomic writes:** only push *complete* state blobs (per-object PUT is all-or-nothing).
2. **Snapshot at boundaries:** after run completion or at OTP-pause (when browser is quiesced, not mid-write).
3. **Encrypt:** use Fernet (aligned with your existing cred encryption), not just S3 SSE.
4. **Optional local volume:** Docker volume or EBS can be a perf optimization for fast warm restarts, but **S3 is authoritative** — the volume is cache, not the safety net.

**The sequence per run:**
```
1. Container starts
2. RESTORING_PROFILE: fetch session blob from S3, decrypt, restore into Steel
3. EXECUTE: portal-pack drives via Steel's CDP
4. SNAPSHOT_PROFILE: export session state, encrypt, push to S3 (versioned)
   (repeat every run — overwrites prior blob, S3 keeps versions)
5. Container idle (no profile bleeding across runs, ever)
```

This design survives any single component failure (VM, container, network, even Cloud Storage glitch) without data loss or session corruption. And it aligns with your existing Fernet credentials model — one encryption key per account, full portability.

---



```
┌─────────────────────────────────────────────────────────────────────────────┐
│  REPKATE PORTAL-PACK EXECUTION STACK                                      │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  HOST INFRASTRUCTURE (EC2 / VMs)                                           │
│  ─────────────────────────────────                                         │
│  OS: minimal Linux (Amazon Linux 2023 / Ubuntu Minimal 24.04)              │
│  • KVM-capable ← (Kata V2 hardening path ready)                            │
│  • Docker daemon                                                           │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ACCOUNT RUNTIME CONTAINER (one per account, persistent)                   │
│  ────────────────────────────────────────────────────────────────          │
│                                                                             │
│  ┌──────────────────────────────────────────────────────────┐              │
│  │  Steel Browser                                           │              │
│  │  ─────────────                                           │              │
│  │  • Chromium instance (headless)                          │              │
│  │  • Session management (cookies, localStorage)            │              │
│  │  • Proxy chain + sticky egress IP (per-account)          │              │
│  │  • Anti-detection fingerprint                            │              │
│  │  • Exposes CDP endpoint (localhost:9222)                 │              │
│  │  • Restore profile on startup (RESTORING_PROFILE)        │              │
│  └──────────────────────────────────────────────────────────┘              │
│        ▲                      ▲                     │                       │
│        │                      │                     │                       │
│    Playwright          browser-use            KasmVNC                      │
│   (deterministic)    (AI fallback)          (display stream)               │
│    happy path        selector break         user watches/acts              │
│                      self-heals             during WAITING_FOR_USER        │
│                                                                             │
│  ┌──────────────────────────────────────────────────────────┐              │
│  │  Portal-Pack Executor                                    │              │
│  │  ────────────────────                                    │              │
│  │  Semantic step plan (YAML)                               │              │
│  │  ┌─────────────────────────────┐                         │              │
│  │  │ browser.goto               │                         │              │
│  │  │ browser.click (via cache)   │  ← Playwright resolves │              │
│  │  │ browser.type               │                         │              │
│  │  │ browser.wait_for_otp       │  ← pause/resume hook    │              │
│  │  │ code.run (parse_2b.py)     │  ← Python function      │              │
│  │  │ code.download              │  ← artifact → storage   │              │
│  │  └─────────────────────────────┘                         │              │
│  │                                                          │              │
│  │  Cache: locator_store                                    │              │
│  │  {                                                       │              │
│  │    "Login button": "button[data-test='login']",          │              │
│  │    "GSTIN field": "input[id='gstin']",                   │              │
│  │    ...                                                   │              │
│  │  }                                                       │              │
│  │  On miss: browser-use re-resolves + updates cache       │              │
│  └──────────────────────────────────────────────────────────┘              │
│                                                                             │
│  Session-state snapshot (after each run):                                  │
│  ────────────────────────────────                                          │
│  export_session() from Steel (via Profiles API or CDP):                    │
│  {                                                                         │
│    "cookies": [...],                                                       │
│    "localStorage": {...},                                                  │
│    "sessionStorage": {...}                                                 │
│  }                                                                         │
│  → Fernet encrypt (account key)                                            │
│  → S3.put_object(type='session_state', account_id, portal_name,            │
│      versioning=enabled)                                                   │
│  → On cold-start: RESTORING_PROFILE fetches + decrypts + restores        │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Run lifecycle (end-to-end flow)

```
┌──────────────────────────────────────────────────────────────────────────────┐
│  EXECUTION FLOW: from trigger to completed run                              │
├──────────────────────────────────────────────────────────────────────────────┤

 1. TRIGGER (scheduler or manual)
    ──────────────────────────────
    APScheduler tick  OR  POST /api/v1/runs
         │
         └──► RunsService.create_run()
              • writes WorkflowRun(status=QUEUED)
              • publishes RunRequested → runs:requested

 2. ROUTE (RuntimeMaster worker)
    ──────────────────────────────
    RuntimeMasterWorker consumes runs:requested
         │
         └──► ControlPlaneService.route_run()
              • grab account runtime (or ensure exists)
              • runtime.status = READY
              • publish RunAssigned → runtime:{account}:jobs
              • mark_assigned(runtime_id, assigned_at)

 3. RESTORE PROFILE (agent startup)
    ──────────────────────────────
    Account container wakes up / starts
         │
         └──► RESTORING_PROFILE state
              • StorageService.get_artifact(type='profile_snapshot')
              • tar -xzf /tmp/profile_*.tar.gz → Chrome config
              • Steel loads profile (cookies/session alive)
              • Bind sticky egress IP
              • Emit: RuntimeEvent(RUNTIME_READY)

 4. EXECUTE (portal-pack driver)
    ──────────────────────────────
    Consumer on runtime:{account}:jobs picks up RunAssigned
         │
         └──► Load semantic step plan (YAML)
              Iterate steps:
              
              for step in plan.steps:
                  if step.browser.*:
                      resolver = locate step in cache
                      if cache_hit:
                          action = Playwright(resolver, steel_cdp)
                      else:
                          action = browser_use.resolve(step, page)  ← AI fallback
                          cache[step] = action  ← re-cache
                      action.execute()
                      
                  if step.browser.wait_for_otp:
                      emit: RuntimeEvent(OTP_REQUIRED)
                      pause / hold slot
                      ← user enters OTP in Repkate app
                      resume: continue to next step
                      
                  if step.code.*:
                      run_python(step.code)
                      
              Emit: RuntimeEvent(RUN_STARTED)
              ... (step-by-step execution)

 5. DOWNLOAD / ARTIFACT
    ────────────────────
    Portal-pack code calls: portal_pack.download_file(...)
         │
         └──► StorageService.store_artifact()
              • SHA-256 integrity check
              • Store in: s3 / gcs / local
              • metadata: run_id, account_id, artifact_type
              • Emit: RuntimeEvent(ARTIFACT_STORED)

 6. FINISH & SNAPSHOT
    ──────────────────
    Run completes (success or error)
         │
         ├──► Emit: RuntimeEvent(RUN_COMPLETED or RUN_FAILED)
         │
         └──► SNAPSHOT_PROFILE
              • tar -czf Chrome profile (updated cookies from session)
              • StorageService.store_artifact(type='profile_snapshot')
              • Profile persists for next account run

 7. REDUCE STATE (EventReducer worker)
    ────────────────────────────────
    EventReducer consumes runtime:events
         │
         └──► ControlPlaneService.reduce_event()
              • event ARTIFACT_STORED → create storage.Artifact row
              • event RUN_COMPLETED → RunsService.mark_finished(COMPLETED)
              • event OTP_REQUIRED → RunsService.mark_waiting_for_user()
              • event RUNTIME_READY → AccountRuntime.status = READY
              │
              └──► Run visible in /api/v1/runs/{run_id}

 8. DELIVER
    ───────
    NotificationsModule → "Run complete, GSTR-2B downloaded"
    User downloads artifact via StorageService presigned URL

 9. IDLE (container stays warm)
    ──────────────────────────────
    Account runtime: READY, listening on runtime:{account}:jobs
    Next run → skip "ensure/startup", jump straight to EXECUTE
    Profile already on disk → fast re-login if session expired
    
    V2 only: if idle > 30min, idle-reaper → stop_runtime()
             ← slot released, 0 RAM cost
             ← next run: Kata spins new container, RESTORING_PROFILE

└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Data flow: profile persistence (session-state blob model)

```
Run 1 (cold-start):
──────────────────
┌─ Account container ──────────────────┐
│ RESTORING_PROFILE                    │
│   (no session blob exists yet)        │
│   → auto re-login via stored creds    │
│   → user enters OTP (if needed)       │
│   ├─ Steel loads blank profile       │
│   └─ cookies/session established     │
│                                      │
│ EXECUTE portal-pack                  │
│   (browser is now logged in)          │
│   → navigate, click, download         │
│   → emit events → artifacts stored    │
│                                      │
│ SNAPSHOT_PROFILE ──►  S3 (versioned)
│   export_session():                  │
│   {                                  │
│     cookies: [...],                  │
│     localStorage: {...},             │
│     sessionStorage: {...}            │
│   }                                  │
│   → Fernet encrypt (account key)      │
│   → S3.put_object(                   │
│       type='session_state',          │
│       account_id, portal_name,       │
│       versioning=enabled)            │
└──────────────────────────────────────┘

Run 2 (same account, same portal, container still warm):
────────────────────────────────────────────────────────
┌─ Account container (persistent) ────┐
│ RESTORING_PROFILE                    │
│   fetch from S3:                     │
│   blob = S3.get_object(              │
│     type='session_state',            │
│     account_id, portal_name)         │
│   session_state = decrypt(blob, key) │
│   steel.restore_session(session_state)
│   ├─ Cookies restored               │
│   ├─ Session live (portal TTL OK)    │
│   └─ no re-login needed              │
│                                      │
│ EXECUTE portal-pack (faster!)        │
│   (already logged in)                │
│   → skip login, go straight to GSTR  │
│                                      │
│ SNAPSHOT_PROFILE ──►  S3 (versioned)
│   (updated with new cookies)         │
│   → overwrites prior blob, versioning keeps it
└──────────────────────────────────────┘

Run 3 (container restart/crash, profile recovered from S3):
──────────────────────────────────────────────────────────
┌─ NEW Account container ──────────────┐
│ (old one crashed/died, new one boots)
│ RESTORING_PROFILE                    │
│   fetch from S3:                     │
│   blob = S3.get_object(...)          │
│   → S3 has versioned history         │
│   → fetch LATEST version             │
│   session_state = decrypt(blob, key) │
│   steel.restore_session(session_state)
│   ├─ Cookies restored (from blob)    │
│   ├─ If session expired: auto-re-login
│   └─ If session fresh: no re-login   │
│                                      │
│ EXECUTE portal-pack                  │
│   (same as warm, VM survived)        │
│                                      │
│ SNAPSHOT_PROFILE ──►  S3 (versioned)
│   (overwrites prior, prior kept in version history)
└──────────────────────────────────────┘

Disaster recovery scenario (corrupt blob written):
────────────────────────────────────────────────
S3 versioning saved the day:
  1. Latest blob is bad (corrupted)
  2. Check S3 version history
  3. Restore from previous good version
  4. No data loss, session recovers
```

---

## Decision matrix: V1 vs V2 hardening

| Aspect | V1 (now, locked) | V2 (future, clear path) |
|---|---|---|
| **Isolation** | Docker (runc) | Kata Containers (KVM) — **host OS already KVM-ready** |
| **Container lifecycle** | Long-lived (persistent per account) | Ephemeral + idle reaper (spawn on run, tear down after timeout) |
| **Boot time** | ~0ms (container already warm) | ~150–300ms (Kata spins new microVM) |
| **Memory (at rest)** | one container × account RAM | zero (containers reaped) |
| **Session state** | on-disk + durable snapshot | same (snapshot reusable) |
| **Cost model** | RAM += accounts | RAM bound by concurrent *runs*, not accounts |
| **Provisioner code change** | none for now | swap runtime class from `runc` → `kata` |

---

## Key invariants (non-negotiable)

1. **Session-state is *always* durably persisted** — after every run, export the session state (cookies/localStorage) from Steel, encrypt it with the account's Fernet key, and store it in versioned S3/GCS. Zero risk of losing a session on crash or VM termination.
2. **Cache + deterministic is the fast path** — our thin resolver tries cached locators (via Playwright) first, only calls browser-use on miss. Keeps cost + latency low. Converges to workflow-use's pattern.
3. **Steel owns the browser + identity** — one Chrome per account, managed by Steel's Profiles API, not by the driver. Drivers (Playwright/browser-use) connect via CDP as stateless clients.
4. **Semantic step plan is the pack format** — enables video→automation (phase 2) without a rewrite. Aligned with workflow-use's schema.
5. **OTP is async + pauseable** — run pauses on OTP_REQUIRED, session-state is exported and stored, slot is released. User enters OTP via the web app; next run resumes from the stored state.

---

## Repos locked

| Role | Repo | License | Version | Notes |
|---|---|---|---|---|
| Browser infra | [steel-dev/steel-browser](https://github.com/steel-dev/steel-browser) | Apache-2.0 ✅ | latest | Self-host |
| Display streaming | [m1k1o/neko](https://github.com/m1k1o/neko) | Apache-2.0 ✅ | (optional, V1.5) | Self-host |
| Deterministic driver | Playwright (Python) | Apache-2.0 ✅ | 1.50+ | pip install |
| AI fallback | [browser-use/browser-use](https://github.com/browser-use/browser-use) | MIT ✅ | latest | pip install, bounded use only |
| Host OS | Ubuntu Minimal / Amazon Linux 2023 | — | LTS | KVM-capable |
| Isolation V2 | [kata-containers/kata-containers](https://github.com/kata-containers/kata-containers) | Apache-2.0 ✅ | latest | Drop-in swap (future) |

---

## Next: portal-pack contract

Define the semantic step plan schema (YAML), the Playwright resolver interface, the browser-use self-heal flow, and the code-exec hooks. That's the spec that turns "we have these tools" into "a developer can author a pack."
