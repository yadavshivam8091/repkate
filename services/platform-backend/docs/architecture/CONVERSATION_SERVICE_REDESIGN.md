# Conversation Service — Clean Redesign

Status: **design / for review** (not yet implemented). Codex has an in-flight
structural reorg uncommitted on `main`; the *behavioral* changes here (stream
durability, unified HITL) layer on top once that lands.

---

## 1. The one principle

> **Durable truth is separate from the live channel. The live channel is never persisted.**

Everything messy today (frame log, `seq`, replay, Last-Event-ID, multiplexed
durable transport) comes from one old decision: *the SSE stream is also the
durable event log*. We reverse it.

- **Durable truth** = rows you can re-fetch: sessions, messages, the workflow
  snapshot, the pending interaction, the run scoreboard.
- **Live channel** = best-effort SSE deltas for smooth UX. If a client misses
  them (drop, refresh, background tab), it re-fetches truth and resubscribes.

**Reload / refresh / reconnect always: fetch history first → then subscribe to live from now on.**

The only thing we give up: re-animating tokens that streamed *during* a
disconnect. The final message is in the re-fetched list, so nothing is lost —
just the typewriter effect across the gap. (This is what ChatGPT/Claude.ai do.)

---

## 2. Target package structure

```
conversation_service/
├── api/
│   ├── router.py          routes only — parse request, call an application service, return
│   └── deps.py            FastAPI deps (current_user, service accessors)
│
├── application/           product lifecycle (the "who/where/how" — NOT the agent brain)
│   ├── session_service.py       create / get / list sessions, bind workflow
│   ├── message_service.py       persist + fetch messages (history projection)
│   ├── generation_service.py    run one turn: invoke engine, stream deltas, seal final message
│   └── interaction_service.py   ONE unified HITL: raise gate, accept answer, resume waiter
│
├── stream/                live delivery ONLY — no durability
│   ├── sse.py             SSE framing (`data: {json}\n\n`, keepalives)
│   └── publisher.py       per-user pub/sub fanout (Valkey prod / in-mem dev)
│                          DELETED: replay, frame store, seq, Last-Event-ID
│
├── engine/                the agent brain (today's chat_engine/, already mostly good)
│   ├── engine.py          PydanticAguiChatEngine — implements ConversationEnginePort
│   ├── memory.py          pydantic-ai message-history load/store
│   ├── translate.py       pydantic-ai events → AG-UI frames
│   ├── llm_factory.py / prompt_loader.py / capabilities.py
│   └── testing/fake_engine.py
│
├── tools/                 domain side-effects (already decent)
│   ├── registry.py
│   ├── handlers/workflow.py   workflow API + composer calls + PERMISSION CHECK lives here
│   ├── handlers/run.py
│   ├── handlers/interaction.py
│   └── clients/               HTTP clients to other services
│
├── presentation/          pure builders, no I/O (from today's engine_helpers.py)
│   ├── message_builders.py
│   ├── state_builders.py
│   └── error_presenters.py
│
├── models.py              ORM: Session (+ pending_interaction), Message, enums
├── ports.py               boundary protocols — keep the good ones (ConversationEnginePort, TurnContext/Result, ToolSpec)
└── module.py              WIRING ONLY. Composer is injected from composer_service, never built here.
```

### Ownership, one line each
- **application** owns *who is talking, where messages live, how stream/reload works*.
- **engine** owns *what the agent thinks — answer vs tool-call, pydantic message history*.
- **tools** own *permission + composer/workflow/run side-effects + domain result*.
- **stream** owns *live fanout only*. **presentation** owns *pure view-building*.

---

## 3. Data model — durable vs dropped

**Durable (fetched on load):**

| Entity | Fields that matter | Fetched by |
|---|---|---|
| Session | id, account/user, scope, status, workflow_id, title, **pending_interaction (json\|null)**, timestamps | `GET /sessions/{id}` |
| Message | id, session_id, role, parts_json, created_at, optimistic_id, gen_id, status, stop_reason | `GET /sessions/{id}/messages` |

**Dropped entirely:**
- `Message.seq` column (frame ordering) — migration to drop.
- The frame log (seq-stamped `runtime` Message rows kept only for replay).
- `recent_push_frames` / replay service.
- Last-Event-ID handling in the router + `sse.py` replay branch.

---

## 4. The projection rule (why dropping the frame log is safe)

> Every live event MUST have a durable projection behind it, or it is purely cosmetic.

| Live SSE event | Durable projection (re-fetched on reconnect) | Who writes the durable copy |
|---|---|---|
| assistant token deltas | final **Message** row | generation_service on seal |
| `STATE_SNAPSHOT` (workflow json) | **workflow draft** row | composer_service |
| `interaction_required` (HITL gate) | **session.pending_interaction** | interaction_service ← **NEW, also the bug fix** |
| run progress | **run scoreboard / run_result** | run plane (already projection-based) |

If nobody is connected when an event fires, the live copy is lost — but the
durable projection already captured the state, so reconnect recovers it by
re-fetch. This is exactly the catch-up philosophy the run plane already uses.

---

## 5. Unified HITL — one concept, and the resume-gap fix falls out

Today there are **two** HITL paths that don't talk to each other:
1. chat-engine tool approval → written to `session.pending_action_json`
2. orchestration job clarification → emitted as an `interaction_required` **frame only**, never written to the session

That split is the resume-gap bug: answering (2) via `/submit` hits the
chat-engine resume check, doesn't match, and the answer is silently dropped.

**Redesign: ONE durable field, `session.pending_interaction`**, carrying not
just the gate but *who is waiting and how to resume*:

```jsonc
{
  "interaction_id": "gate_…",
  "kind": "select | input | approval | otp",
  "prompt": "Which SMS provider…?",
  "fields": [...], "options": [...],
  "resume": {                       // ← the missing link
    "target": "orchestration",      // or "chat_engine"
    "workflow_id": "wf_…"           // continue POST /workflows/{id}/continue with the answer
  }
}
```

`interaction_service.submit(answer)`:
1. validate `interaction_id` against `session.pending_interaction`
2. record the answer as a durable user Message (readable text)
3. clear `session.pending_interaction`
4. dispatch resume per `resume.target` (chat-engine turn **or** orchestration `continue`)
5. stream the continuation live

The submit handler *always* knows how to resume, so a dropped answer becomes
structurally impossible.

---

## 6. Flows (your mental model, concretely)

**New chat** → `POST /sessions` (durable row) → navigate `/chat/{id}`.

**Load / refresh / reconnect** (always history-first):
1. `GET /sessions/{id}` → session + `pending_interaction`
2. `GET /sessions/{id}/messages` → history
3. `GET /workflows/{id}` if bound → current snapshot
4. **then** open SSE → live deltas from now on

**Send message** → `POST /submit {message}` → generation_service runs the engine
turn → streams deltas live → seals final Message (durable).

**HITL**:
- engine or composer hits a gate → interaction_service writes
  `session.pending_interaction` (durable) + emits a live gate frame
- client shows the gate (from live, or from `GET /sessions/{id}` on reload)
- user answers → `POST /submit {interaction}` → record answer, clear pending,
  resume the right waiter → continuation streams

---

## 7. Deletion list (the payoff)

- `stream/sse.py` replay branch + `seq` tracking + Last-Event-ID in `router.py`
- `recent_push_frames` + frame persistence in `handle_push_ingress`
- `Message.seq` column (alembic migration)
- FE reliance on MESSAGES_SNAPSHOT-on-connect + Last-Event-ID (replaced by explicit `GET /messages` first)
- the 1645-line `ConversationService` → split into the four `application/` services

---

## 8. Migration order (each phase independently verifiable)

| Phase | What | Owner | Verify |
|---|---|---|---|
| A | Land Codex's structural reorg (commit the 181 uncommitted files) | Codex | ruff/mypy/pytest green |
| B | Durable `pending_interaction`; unify HITL; write it from BOTH paths → **fixes resume bug** | BE | pytest + live compose→answer→resume |
| C | History-first load; clean `GET /messages` returning chat turns | FE + BE | refresh mid-chat shows full history |
| D | Strip frame log / replay / `seq`; live SSE becomes ephemeral | BE + FE | drop/reconnect recovers via re-fetch |
| E | Split 1645-line service into `application/` services; relocate permissions to tools; move composer wiring out of `module.py` | BE | pytest green, no behavior change |

**Do not start B–E until A is committed** — otherwise we edit half-moved files
and risk clobbering unstaged work.
