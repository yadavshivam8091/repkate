# BE Spec — Next layer: reasoning (thinking) frames + suggestions + interaction fields

**Owner:** Codex (BE), THIS repo only. FE is built in parallel by Claude against the FROZEN §1 contract. Do not touch any frontend repo. Do NOT commit (leave unstaged; known git ref-lock + pre-existing WIP). Keep ruff+mypy clean; add focused tests. Append a per-item note to `agent-memory/AGENT_CONVERSATION.md` when done.

**Goal:** extend the chat stream so Priya can (a) show reasoning/thinking that streams like text, and (b) offer next-step suggestions after a turn — and make sure the existing HITL interaction frames carry everything the FE gate cards need. Reuse the existing builders/bridge from `CHAT_DELTA_BARGE_IN_SPEC.md`; this is additive plumbing, NOT new agent logic.

## 1. FROZEN contract (FE builds to this verbatim)

### 1a. Reasoning (thinking) frames — mirror the TEXT_MESSAGE_* trio, live-only content
Add to `AGUIEvent` + `builders` in `shared/streaming/agui.py`:
```
REASONING_MESSAGE_START   -> { messageId, gen_id }
REASONING_MESSAGE_CONTENT -> { messageId, gen_id, delta }   # live-only, NOT persisted per-tick
REASONING_MESSAGE_END     -> { messageId, gen_id, summary? }  # summary: optional one-line
```
Same casing rules (`messageId` camel, `gen_id` snake). Same `gen_id` fence semantics as text. The reasoning `messageId` is distinct from the text `messageId` of the same turn, but shares the turn's `gen_id`.

### 1b. Suggestions frame — a CUSTOM event emitted after a turn seals
```
CUSTOM { name: "suggestions", value: { context: "post_turn"|"idle", items: [ { id, title, prompt } ] } }
```
`prompt` is the text that gets sent if the user taps the chip. Max ~4 items. `gen_id` optional.

### 1c. Interaction (HITL gate) frame — VERIFY/EXTEND it carries these fields
The existing `interrupt()` path emits `CUSTOM { name: "interaction", value: {...} }`. Ensure `value` includes:
```
{ interaction_id, kind: "approval"|"otp"|"credential"|"input",
  title, prompt,
  fields?: [ { name, label, type, required?, options? } ],   # for input/credential
  options?: [ { id, label, style? } ],                        # for approval (e.g. approve/reject)
  risk_level?: "low"|"medium"|"high" }
```
If the current frame already has equivalents under different keys, ADD these keys (keep old for back-compat) so the FE has a stable shape. Do not change the resume/answer path (`/submit` type=interaction with interaction_id+value, or `/continue`).

## 2. Work

**A. Reasoning frames (commit-worthy slice):**
- Add the 3 enum values + 3 builders (1a).
- In the conversation engine bridge (`conversation_service/service.py` `_consume_engine`/`_emit_text_delta` area): if the engine's `stream_turn` yields a `("reasoning", text)` (or `("thinking", text)`) kind, bridge it to `REASONING_MESSAGE_*` exactly like text deltas — `REASONING_MESSAGE_START` (persisted, gets seq) at first reasoning chunk, `REASONING_MESSAGE_CONTENT` LIVE-ONLY per chunk (do not append_frame), `REASONING_MESSAGE_END` (persisted) at the end of the reasoning segment. Buffer server-side; persist only a short `summary` (first ~120 chars or engine-provided) on END — NOT the full token stream.
- If the engine never yields reasoning, emit nothing (graceful — no fabricated reasoning).
- Stamp the turn's `gen_id` on all reasoning frames so the FE fence + supersede seal apply (on barge-in, also seal an open reasoning block with `REASONING_MESSAGE_END` before the text END/RUN_CANCELLED).
- Test: a turn whose engine yields reasoning produces START + ≥1 live CONTENT + END; CONTENT not in the durable log; reasoning frames carry the turn `gen_id`.

**B. Suggestions frame:**
- Add an optional `suggestions: list[{id,title,prompt}] | None` to `TurnResult` (ports.py). After `_seal_complete_generation`, if `result.suggestions`, emit `CUSTOM{name:"suggestions", value:{context:"post_turn", items: result.suggestions}}` (persisted is fine — it's small).
- No generator logic required; just plumb whatever the engine returns. If None, emit nothing.
- Test: a TurnResult with suggestions emits the CUSTOM frame with the items.

**C. Interaction fields:**
- Locate where `interrupt()`/the orchestration emits `CUSTOM{name:"interaction"}` (workflow_orchestration_service context.py / adapters/interactions.py). Ensure the emitted `value` has the §1c keys (kind/title/prompt/fields/options/risk_level). Add a small mapper if needed; keep existing keys.
- Test: the interaction frame includes kind + prompt + (fields or options).

## 3. Acceptance
- ruff + mypy clean on changed files; new tests green; existing suite still green; `alembic heads` single (only add a migration if you add columns — reasoning/suggestions need none).
