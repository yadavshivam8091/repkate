# BE Spec — #3: Pydantic AI chat engine adapter + wiring

**Owner:** Codex (BE), THIS repo only. Do NOT touch the frontend, the `workflow_orchestration_service` LangGraph (deploy/run) or its `context.py`/`AuthClaims`, the streaming transport, or the durable seq log. Do NOT commit (leave unstaged; known git ref-lock). **ruff + mypy clean** on changed files; add tests; don't ADD new suite failures. Append a per-item note to `agent-memory/AGENT_CONVERSATION.md`.

**Pre-existing failures to ignore (NOT yours):** `test_conversation_frame_log` (stale `recent_push_frames` signature vs the authz `AuthClaims` refactor), `test_user_repository` + `test_billing_service` (`FakeSession` lacks `.execute` for authz `_get_system_role_id`). These come from the committed authz merge — do not chase them, but do not add more.

## Goal
Build the real chat engine: a **Pydantic AI** agent that drives the new `tools/` registry and streams over our existing AG-UI frames + HITL. Replace `module.py`'s `_DeferredEngine` (and the `None`/`_DeferredWorkflows` service clients) with the real engine + real service clients. "This must be proper" → ports & adapters, framework isolation (`pydantic_ai` only in the engine adapter + `tools/registry.py`), clean typed code.

**Keep the OLD code for reference — do NOT delete** `conversation_graph/` or `adapters/langgraph_engine.py`. Just stop wiring them (`module.py` points at the new engine). Cleanup is a later task.

## The proven streaming contract (mirror it)
`adapters/langgraph_engine.py` (`LangGraphEngineAdapter`) is the template:
- `supports_streaming = True`
- `async def run_turn(context: TurnContext) -> TurnResult`
- `async def stream_turn(context) -> AsyncIterator[tuple[str, Any]]` yielding `("delta", text)`, `("reasoning", text)`, and finally `("final", TurnResult)`.
The service bridge `service.py::_consume_engine` already consumes `"reasoning"`/`"thinking"`/`"delta"`/`"final"`. You will ADD a `"tool"` kind (below).

## 1. `adapters/pydantic_ai_engine.py` (NEW) — `PydanticAIEngineAdapter(ConversationEnginePort)`
- `supports_streaming = True`; implement `run_turn` + `stream_turn`.
- Build the agent ONCE: `Agent(model, deps_type=TurnDeps, instructions=PRIYA_PROMPT)` where `model` comes from the existing `adapters/llm_factory.py` (provider-swappable; keep it). `pydantic_ai` is imported here + in `tools/registry.py` ONLY (guarded).
- `tools/registry.register_tools(agent)` to attach the tools.
- `stream_turn`: run via Pydantic AI streaming (`agent.iter()` / `run_stream_events()`); map its events to our kinds:
  - text token delta → `("delta", text)`
  - thinking/reasoning delta → `("reasoning", text)` (+ a one-line `summary` on reasoning end if available, since the bridge supports `active.reasoning_summary`)
  - **tool call** (start/args/end/result) → `("tool", {...})` (NEW kind — see §2)
  - end → `("final", TurnResult)` assembled from the run (see §3)
- `run_turn`: non-streaming fallback returning the assembled `TurnResult` (degrade like the old adapter's `_degrade`).
- Deps: build `TurnDeps.from_turn_context(context)` and pass as `deps=` to the agent run, so `RunContext[TurnDeps]` carries `AuthClaims` (already framework-agnostic). The auth/JWT must NOT appear in any tool's LLM-visible schema (Pydantic AI excludes `RunContext` — verify).
- **Persona:** prompts say "Lavya" → use **"Priya"** consistently (instructions + any reused prompt text).

## 2. Tool-call frames — extend the bridge (so the FE renders tool activity)
The FE already handles `TOOL_CALL_START/ARGS/END/RESULT` (with `gen_id`). Make the BE emit them:
- Add a `"tool"` kind to `stream_turn`'s output carrying `{phase: "start"|"args"|"end"|"result", tool_call_id, tool_call_name?, delta?, content?}`.
- In `service.py::_consume_engine`, handle `kind == "tool"` → call new `_emit_tool_*` helpers (mirror `_emit_text_delta`/`_emit_reasoning_delta`) that build `builders.tool_call_start/args/end/result(...)` (already exist in `shared/streaming/agui.py`), stamp the turn `gen_id` + `session_id`, and publish LIVE (do NOT persist per-arg-delta; persist only start/end like text). Keep frame emission in the service, consistent with the existing pattern.

## 3. Surfacing rich tool outputs (workflow card / suggestions / gates)
The tool handlers (`tools/handlers/*`) return rich `TurnResult`s (TextPart, WorkflowConfigPart, SuggestionsPart, WorkflowPickerPart, `pending_action_json`). The Pydantic AI tool wrapper returns only `assistant_text` to the LLM — so the rich Parts must be surfaced as FRAMES, not lost:
- When a tool executes and its `TurnResult` carries non-text parts, emit the matching frames during/after the tool call: workflow_json → `STATE_SNAPSHOT`/`STATE_DELTA`; suggestions → `CUSTOM{name:"suggestions"}`; an interaction/picker → `CUSTOM{name:"interaction"}`; and set the session `pending_action_json`. The LLM gets the text summary to continue; the FE gets the rich frames.
- Design this cleanly (a small "surface a TurnResult as frames" helper in the engine adapter or service, reused by both tool execution and the final result). Don't leak `pydantic_ai` into the handlers.

## 4. HITL — side-effecting tools gated
`tools/registry` marks `run_workflow`/`pause`/`activate` `requires_approval=True`. Wire Pydantic AI's deferred-tool / approval flow:
- When the agent wants a gated tool, the run yields a `DeferredToolRequests` → emit `CUSTOM{name:"interaction"}` (kind=approval, with title/prompt/options) + persist `pending_action_json` + end the turn (`TEXT_MESSAGE_END{finish_reason:"interrupt", interrupt_cause:"agent_hitl"}` if mid-text).
- On the user's approval (next `submit{type:interaction_response}`), resume: feed `DeferredToolResults(approvals=…)` + the prior message history back to the agent and continue. Reuse the existing interaction-resume path / `pending_action` where possible.

## 5. Wire `module.py` (the swing factor — VERIFY FIRST)
Replace `self._engine = _DeferredEngine()` with the new adapter, and replace the deferred/`None` service clients in `Services(...)` with REAL clients: `workflows`, `composer`, `runs`, `invocations`, `interactions`, `workflow_output`, `authz`.
- **First verify** whether real client adapters already exist (the other modules — `workflow_metadata_service`, `composer_service`, `workflow_invocation_service`, `workflow_execution_service`, `user_interaction_service` — likely expose service classes; the app's module/DI system wires modules). Construct/inject them following the app's existing module-wiring pattern (read `BaseModule`/how other modules get their cross-module deps).
- If a clean client/adapter is missing for a given service, build a thin typed adapter to the existing service (ports & adapters — match `tools/ports.py`). Report which ones had to be built.
- Keep the `_DeferredWorkflows` guard only for the genuinely-unsupported case (workflow-bound session create via the 202 flow) if still needed; otherwise remove.

## 6. Deps + tests + quality
- Add `pydantic-ai` (pinned exact version) via `uv add`.
- Tests: engine adapter `stream_turn` emits delta/reasoning/tool/final; tool-frame emission; rich-Part surfacing (workflow STATE + suggestions); HITL gate emit + resume; `module.py` constructs the engine + real clients (smoke). Use fakes for the LLM (don't hit a real model in unit tests).
- ruff + mypy clean on changed files; whole suite green except the 3 known pre-existing authz failures.

## Acceptance
A chat turn through `POST /submit` → SSE streams `TEXT_MESSAGE_*` (+ `REASONING_*` if the model thinks) + `TOOL_CALL_*` when the agent calls tools, surfaces workflow/suggestion/gate frames, and gates side-effecting tools via `CUSTOM{interaction}`. `module.py` wires the real engine + real service clients. Old `conversation_graph`/`langgraph_engine` left intact for reference. Framework-isolated, ruff/mypy clean.
