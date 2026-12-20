# BE Spec — Chat text deltas on SSE + `gen_id` barge-in (Codex task)

**Owner:** Codex (BE). FE (`repkate-web-platform`) is built in parallel by Claude against the SAME contract in §1. Do not change FE.
**Goal:** Stream assistant TEXT deltas over the durable per-session SSE event stream (today they only flow on the ephemeral NDJSON `POST /sessions/{id}/stream`), tag every frame with a `gen_id`, and add cancel-and-supersede so a user message mid-stream cleanly interrupts the in-flight generation.

**Branch first:** `git checkout -b feat/chat-delta-bargein` before any edit. Commit per step (A, B, C). Keep `ruff` + `mypy` clean on changed files. Add/extend tests mirroring existing `conversation_service` tests.

**Repo anchors (already audited):**
- `src/repkate_backend/shared/streaming/agui.py` — `AGUIEvent` enum (has `text_message_*` + `messages_snapshot` values, **no builders**), `AGUIFrame` (extra="allow"), `builders`, `_frame()`.
- `src/repkate_backend/modules/conversation_service/service.py` — `stream_turn` path (~388-505), `handle_push_ingress()` (~144-180, calls `append_frame`).
- `src/repkate_backend/modules/conversation_service/adapters/langgraph_engine.py` — yields `("delta", text)` from `astream()` (~77-108).
- `src/repkate_backend/modules/conversation_service/router.py` — `GET /sessions/{id}/events` SSE (~184), `POST /sessions/{id}/stream` NDJSON (~120-142), `POST /sessions/{id}/submit` (~168-181).
- `src/repkate_backend/modules/conversation_service/schemas.py` — `SubmitRequest` (~272-279, `extra="forbid"`).
- `src/repkate_backend/modules/conversation_service/models.py` — `Session.next_seq` (~138-142), `Message` row with `seq` (~205).
- `src/repkate_backend/modules/conversation_service/repository.py` — `append_frame()` assigns gapless `seq` under row-lock (~132-152).
- `src/repkate_backend/modules/conversation_service/push/sse.py` — live fan-out + Last-Event-ID dedup.
- `docs/architecture/STREAMING_CONTRACT.md` — line ~399: **"Never persist token deltas per-tick."** Honor this.

---

## 1. Shared contract (FROZEN — FE builds to this exactly)

### 1.1 Envelope: add `gen_id`
- Add an integer **`gen_id`** to the frame envelope (alongside `runId`/`ref_id`/`node_id`/`seq`). Add it as an optional field on `AGUIFrame` and thread it through `_frame()` (`gen_id: int | None = None`).
- `gen_id` is a **per-session monotonic counter**, minted **under the same row-lock that assigns `seq`**. A new value is minted **once per assistant generation/turn** (at `TEXT_MESSAGE_START`). EVERY frame belonging to that turn (START, CONTENT, END, and any RUN/STEP frames that turn spawns) carries the SAME `gen_id`.
- The session has exactly ONE `active_gen_id` at a time (the latest minted). Persist it on `Session` (e.g. `Session.active_gen_id`) and add `Session.next_gen` counter (mirror `next_seq`).
- NOTE: live-only `TEXT_MESSAGE_CONTENT` frames are NOT persisted (see §2) and may have no `seq`, but they MUST carry `gen_id`. `gen_id` is the fence key; `seq` is only for ordered replay of persisted frames.

### 1.2 New `builders` (in `agui.py`)
```
builders.text_message_start(*, message_id, gen_id, run_id=None, ref_id=None, role="assistant")
    -> TEXT_MESSAGE_START { messageId, gen_id, role }
builders.text_message_content(*, message_id, gen_id, delta, run_id=None, ref_id=None)
    -> TEXT_MESSAGE_CONTENT { messageId, gen_id, delta }
builders.text_message_end(*, message_id, gen_id, finish_reason, interrupt_cause=None, run_id=None, ref_id=None)
    -> TEXT_MESSAGE_END { messageId, gen_id, finishReason, interrupt_cause? }
builders.messages_snapshot(*, messages, run_id=None, ref_id=None, session_id=None)
    -> MESSAGES_SNAPSHOT { messages }   # messages: list of {id, role, content, status, stop_reason?}
```
- `finishReason ∈ {"stop","tool_call","interrupt"}`. `interrupt_cause ∈ {"user_barge_in","agent_hitl","natural_stop"}` (only when finishReason="interrupt").
- Field casing per existing convention: AG-UI standard fields camelCase (`messageId`, `finishReason`, `delta`); Repkate envelope keys snake_case (`gen_id`, `interrupt_cause`, `ref_id`).

### 1.3 `RUN_CANCELLED.reason` discriminator (extend existing builder)
- `reason` MUST always be populated. Allowed: `{"superseded_by_user","edit_superseded","user_stop","hitl_ttl_expired"}`.

### 1.4 `/submit` new optional fields (extend `SubmitRequest`)
- Add `supersede_gen_id: int | None = None` and `optimistic_id: str | None = None`. (Keep `extra="forbid"`; just add the fields.)
- `last_seq_seen: int | None = None` (accept, used for diagnostics; no hard dependency).

### 1.5 New CUSTOM events (Step C)
- `CUSTOM{ name:"turn_queued", value:{ after_run_id, queued_seq, message_preview? } }`
- `CUSTOM{ name:"barge_in_options", value:{ run_id, options:[...], default } }`

---

## 2. Step A — Text deltas on the SSE stream (do first; commit)

**Outcome:** an assistant chat turn streams `TEXT_MESSAGE_START` → many `TEXT_MESSAGE_CONTENT` → `TEXT_MESSAGE_END` over `GET /sessions/{id}/events`, reconnect-safe, WITHOUT persisting per-token deltas.

1. Add the four builders in §1.2 (you may add `gen_id` plumbing now or in Step B, but wiring it now is cleaner).
2. In `service.py`, when the conversation runs a chat turn via the engine (`stream_turn` / `langgraph_engine` `("delta", text)`), bridge it INTO this session's own AG-UI stream:
   - At turn start: mint `message_id` (uuid) and (Step B) `gen_id`; **`append_frame` the `TEXT_MESSAGE_START`** (persisted, gets `seq`) and fan it live.
   - Per `("delta", text)`: build `TEXT_MESSAGE_CONTENT` and **fan it LIVE ONLY via the SSE publisher — do NOT `append_frame`** (honors "never persist token deltas"). Buffer the text server-side in memory for the sealed message.
   - At turn end: **`append_frame` the `TEXT_MESSAGE_END`** (persisted) AND persist the assembled full text as the durable `Message` row (`status="complete"`, role assistant). Reconnect replay reconstructs the turn from START+END + the persisted Message (or a `MESSAGES_SNAPSHOT`), never from token deltas.
3. Keep the existing NDJSON `POST /sessions/{id}/stream` working if other code depends on it, but the SSE path is now the source of truth. (Preferred: have the NDJSON path delegate to the same bridge so there is one code path. If risky, leave NDJSON as-is and additionally drive SSE.)
4. Tests: a chat turn produces START + ≥1 CONTENT (live) + END on the SSE; the durable log after the turn contains START, END, and the Message, but NOT the per-tick CONTENT frames; reconnect replay yields the full assembled text.

## 3. Step B — `gen_id` + cancel-and-supersede (commit)

**Outcome:** a `submit{type:message, supersede_gen_id}` mid-stream cancels the in-flight talk turn, seals its partial as an `interrupted` message, and starts the new turn under `gen_id+1`.

1. Add `Session.next_gen` + `Session.active_gen_id`; mint `gen_id` under the `seq` row-lock at `TEXT_MESSAGE_START`; set `active_gen_id`. Stamp `gen_id` on every frame of the turn.
2. Extend `SubmitRequest` (§1.4). In the submit handler, under the session row-lock:
   - **Stale-check:** if `supersede_gen_id` is None OR no talk gen is in flight → append a normal new turn (no cancel). (Step C refines the "any talk gen streaming" rule.)
   - **Talk in flight:** signal the chat engine to CANCEL the in-flight generation — actually abort the asyncio task / close the provider stream so upstream token spend stops (reuse the existing `ctx.cancel` primitive used by edit/same-user-supersede if available). Then, IN seq order stamped with the OLD `gen_id`: `TEXT_MESSAGE_END{finishReason:"interrupt", interrupt_cause:"user_barge_in"}` then `RUN_CANCELLED{reason:"superseded_by_user"}`.
   - **Persist the partial** assembled from the SERVER-SIDE BUFFER (not an engine final-message helper — it never fires on abort) as a durable `Message` `status="interrupted", stop_reason="user_barge_in"`.
   - THEN mint `gen_id+1`, set `active_gen_id`, persist the new user `Message` (reconcile `optimistic_id`), start the new turn.
3. **Ordering guarantee:** steps (seal old) → (mint new) → (start new) all happen under the ONE row-lock that hands out `seq`, so the old turn's terminal frames are guaranteed LOWER `seq` than the new turn's START. Any late CONTENT(gen=old) the engine emits post-cancel is dropped by the FE fence (gen mismatch) and never persisted.
4. Tests: barge-in mid-stream → exactly one `TEXT_MESSAGE_END{interrupt,user_barge_in}` + one `RUN_CANCELLED{superseded_by_user}` for old gen, an `interrupted` Message persisted, new turn START carries `gen_id+1`; stale-`supersede_gen_id` (talk already finished) appends a normal turn with NO spurious cancel.

## 4. Step C — Disposition + race hardening (commit)

1. **Run-guard:** if a `submit{type:message}` arrives while an EXPENSIVE run is executing (build/execute), DO NOT cancel — enqueue (`Session.queued_turns`), return 202, emit `CUSTOM{turn_queued}`; drain on `RUN_FINISHED/ERROR/CANCELLED` (collapse consecutive queued messages into one). Explicit abort stays on `DELETE /workflows/{id}` (→ `RUN_CANCELLED{reason:"user_stop"}`).
2. **Gate safety (reversible-vs-irreversible):** tag each HITL gate (`UserInteraction`) at creation with `side_effecting: bool` (+ `parent_run_class`), derived from the filing-firewall/run classification. On `submit{type:message}` while a gate is open:
   - If the message IS the gate answer → route to `interrupt_response` (`/continue`, Command-resume) — NOT a barge-in.
   - If it's a redirect AND the parked run is **non-side-effecting** → redirect-supersede (`ctx.cancel` → `RUN_CANCELLED{reason:"edit_superseded"}`, complete the `UserInteraction` as cancelled), start new turn.
   - If it's a redirect AND the parked run **IS side-effecting** → DO NOT auto-cancel; enqueue + emit `CUSTOM{barge_in_options:[answer_gate, queue_redirect, explicit_stop], default:answer_gate}`. Abandoning requires explicit Stop + confirm. Never let an LLM classifier auto-cancel a side-effecting parked run.
3. **Race fix — reconnect mid-barge-in:** wrap the seal+advance bundle (emit terminal frames, persist interrupted Message, advance `active_gen_id`, persist user Message, emit new START) in ONE DB transaction. Make the seal **idempotent** keyed by `(session_id, superseded_gen_id)` (a retried `submit` with a stale `supersede_gen_id` must not double-seal). Add a crash-recovery complete-forward sweep (on next access, if a gen was cancelled-but-not-advanced, finish forward). Enforce `optimistic_id` uniqueness `(session_id, optimistic_id)`.
4. **Race fix — rapid double barge-in:** change the talk stale-check from "is the NAMED gen still in flight?" to "is ANY talk gen currently streaming?" — if a talk gen is live but a different one, supersede THAT live gen (don't misclassify as natural-finish→append). Track each gen's terminal `stop_reason` to distinguish natural-finish from superseded.
5. Tests for: queued turn behind a run; side-effecting gate NOT cancelled by a typed message; idempotent seal under retry; rapid double barge-in supersedes the live gen (latest wins) with no orphaned/abandoned billing turn.

---

## 5. Acceptance
- `ruff` + `mypy` clean on changed files; `alembic heads` single/linear after any new column migration (new `Session`/`UserInteraction`/`Message` columns need a hand-written migration).
- New tests green; existing `conversation_service` tests still pass.
- Manual: curl the SSE for a session, run a chat turn → observe START/CONTENT(live)/END; POST a `submit{supersede_gen_id}` mid-turn → observe interrupt seal + new gen.
- Write a short handoff note to `agent-memory/AGENT_CONVERSATION.md` (what landed per step, any contract deviations) when done.
