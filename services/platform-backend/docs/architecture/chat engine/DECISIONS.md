# Chat Engine — Architecture Decisions

Key design choices for the conversation service V1 chat engine.

---

## 1. Streaming: AG-UI via pydantic-ai AGUIAdapter

**Decision:** Use pydantic-ai's `AGUIAdapter` for all frontend streaming instead of custom SSE.

### What we use from pydantic-ai

| Layer | Component | Reason |
|---|---|---|
| Request parsing | `AGUIAdapter.build_run_input()` | Standard AG-UI protocol. Auto-parses messages, state, tools, history. |
| Agent execution | Our `AgentRunner.run()` | Multi-agent pipeline: intent → orchestrator → workflow/info/execution. |
| Event streaming | `AGUIAdapter.encode_stream()` | Standard SSE encoding. All AG-UI event types handled (text, tools, interrupts, custom). |
| Tool approval | AG-UI interrupts via `DeferredToolRequests` | Built-in HITL card support. Pause → user approves → resume. |
| State sync | `StateDeps[StateModel]` + Pydantic | Auto-validates incoming state from frontend against typed model. |

### Flow

```
POST /chat (AG-UI RunAgentInput)
  │
  ▼
AGUIAdapter.build_run_input(request.body)
  │
  ▼
Our pipeline: AgentRunner.run(state, context)
  ├── IntentAgent (pydantic-ai Agent) → IntentSummary
  ├── Orchestrator (deterministic) → route
  └── Workflow/Execution/Info Agent → result
  │
  ▼
map_result_to_agui_events(result):
  - clarification items → suggestions (chips) or interaction (card)
  - ready + success     → TEXT_MESSAGE with confirmation
  - blocked             → TEXT_MESSAGE with error
  │
  ▼
AGUIAdapter.encode_stream(events) → SSE → Frontend
```

### What we drop

| Old component | Why dropped |
|---|---|
| Custom SSE handler in `api/router.py` | Replaced by AGUIAdapter |
| `stream/progress.py` custom transport | Replaced by AG-UI protocol |
| Custom `_sse()` frame formatter | AGUIAdapter handles SSE encoding |
| Custom event mapping helpers | AG-UI event types are standard |


---

## 3. Intent Schema: Discriminated union (not nullable fields)

**Decision:** `IntentSchema = Annotated[Union, Field(discriminator="intent")]` with a shared `BaseIntent` parent.

### Why

From the eval: discriminated union moved the locked model from ~80% to ~90%. Nullable fields let the LLM produce "everything null." The discriminator forces a commit to exactly one type.

---

## 4. Tools: Domain files with `register(registrar)`

**Decision:** Tools are grouped by domain (capability_tools.py, workflow_tools.py, etc.). Each file exports `register(registrar)`. Agents register only the tools they need.

### Why

No monolithic registry. Adding a tool = add function to domain file. Each agent selects its tools:

- IntentAgent → intent_schema_tools + capability_tools
- WorkflowAgent → workflow_tools
- InformationAgent → workflow_tools + run_tools

---

## 5. Conversation state: Persisted operation record

**Decision:** `ConversationState` is a database record, not reconstructed from chat history. State machine tracks IDLE/RUNNING/BLOCKED/QUEUED/WAITING with a FIFO message queue.

### Why

From the architecture doc: *"Anti-pattern (banned): interpreting a control word by re-sending chat history to the LLM and hoping it infers what's pending."*

---

## 6. Model: gpt-5-mini with reasoning_effort=low

**Decision:** Locked model. Pinned `reasoning_effort=low`. Proved optimal in eval (90-93%, zero condition-dropped).

### Why

`minimal` over-commits (skips gates, once dropped a `when`). `medium/high` deliberates into blank answers. `low` is the best band for this task.

---

## 7. Agent Memory, Message Saving & Compaction

**Decision:** Two separate history stores. Application history (frontend rendering) in `Message` table. Pydantic-ai history (LLM context) in `Session.agent_history_json`. Auto-save via pydantic-ai hooks. Compaction via cheap LLM summarization of old messages.

### 7.1 Two histories, two consumers

| | Application History | Pydantic-ai History |
|---|---|---|
| **Where** | `Message` table, `parts_json` (JSONB) | `Session.agent_history_json` (JSONB) |
| **What it stores** | User text, assistant text, interaction cards, suggestion chips | Full tool call chain: `ToolCallPart → ToolReturnPart → TextPart` |
| **Consumer** | Frontend (rendering), compaction, analytics, recovery | LLM (via `agent.run(message_history=...)`) |
| **Tool calls visible?** | No — only text/cards/events | Yes — LLM sees every tool call, args, and results |
| **Updated** | Every turn: save user + assistant messages to `Message` table | Every turn: `result.all_messages_json()` replaces old value |

### 7.2 Turn lifecycle — both histories updated via hooks

```python
# chat_engine/persistence.py

@agent.hook.before_run
async def save_user_message(ctx: RunContext):
    """Auto-save user message to Message table before pipeline starts."""
    await message_service.save_message(
        session_id=ctx.deps.session_id,
        role="user",
        text=ctx.prompt,
        source_kind="chat",
    )


@agent.hook.after_run
async def save_assistant_message(ctx: RunContext, result):
    """Auto-save assistant response to Message table after pipeline completes."""
    parts = _extract_parts_from_result(result)
    await message_service.save_message(
        session_id=ctx.deps.session_id,
        role="assistant",
        parts_json=parts,
        source_kind="chat",
    )
    # Sync pydantic-ai history for next LLM call
    session = await session_service.get(ctx.deps.session_id)
    session.agent_history_json = result.all_messages_json()
    await session_service.save(session)


@agent.hook.before_model_request
async def inject_compacted_context(ctx: RunContext, request):
    """Before every LLM call, inject compacted conversation summary if any."""
    context = await compaction.load_context(ctx.deps.session_id)
    if context:
        request.system_prompt = f"[Previous conversation]\n{context}\n\n{request.system_prompt}"
```

### 7.3 Compaction strategy

When Application history exceeds 20 active messages (configurable):

1. **Summarize** oldest messages (all except last 10) via cheap LLM call
2. **Save** the summary as a system message: `{role: "system", parts: [{type: "text", text: "[Summary] User created a Slack workflow for #alerts. Agent asked for channel, user said #alerts..."}]}`
3. **Mark** those old messages as compacted: `compacted_at = NOW()`
4. **Keep** last K active messages (K=10) + the compaction summary

```python
# chat_engine/compaction.py

COMPACT_THRESHOLD = 20   # compact when active messages > this
KEEP_ACTIVE_COUNT = 10    # keep this many recent messages as full text

async def compact_if_needed(session_id: str) -> bool:
    """If active message count > threshold, summarize old messages."""
    active = await message_service.get_active_messages(session_id)
    if len(active) <= COMPACT_THRESHOLD:
        return False

    to_summarize = active[:-KEEP_ACTIVE_COUNT]   # oldest messages
    summary = await _summarize(to_summarize)      # cheap LLM call
    
    await message_service.save_message(
        session_id, "system", 
        parts=[{"type": "text", "text": f"[Summary] {summary}"}],
    )
    await message_service.mark_compacted([m.id for m in to_summarize])
    return True


async def load_context(session_id: str) -> str | None:
    """Load LLM context: uncompacted messages + compaction summary."""
    messages = await message_service.get_active_messages(session_id)
    if not messages:
        return None
    
    # Compacted messages become a summary system prompt
    summary = [m for m in messages if m.role == "system"]
    recent = [m for m in messages if m.role != "system"]
    
    parts = []
    if summary:
        parts.append(summary[-1].text)   # latest compaction summary
    return "\n".join(parts) if parts else None
```

### 7.4 Message fields

| Field | Already exists? | Purpose |
|---|---|---|
| `session_id` | ✅ FK → Session | Which conversation |
| `role` (user/assistant/system) | ✅ Enum | Who said it |
| `parts_json` | ✅ JSONB | AG-UI parts: text, interaction cards, suggestion chips |
| `source_kind` | ✅ Enum | chat / tool_result / runtime / system |
| `created_at` | ✅ DateTime | When created — used for ordering |
| `compacted_at` | ⏳ **NEW** | DateTime, nullable. NULL = active. Set = summarized into compaction. |

### 7.5 What each turn saves

| Event | Save to Message table | Save to agent_history_json |
|---|---|---|
| User sends "Add a Slack step" | `{role:"user", parts:[{type:"text", text:"Add a Slack step"}]}` | — (via AG-UI RunAgentInput) |
| Agent asks "Which channel?" with chips | `{role:"assistant", parts:[{type:"text", text:"Which channel?"}, {type:"suggestions", items:[...]}]}` | `result.all_messages_json()` |
| Agent shows interaction card | `{role:"assistant", parts:[{type:"interaction", kind:"input", fields:[...]}]}` | `result.all_messages_json()` |
| Compaction runs | `{role:"system", parts:[{type:"text", text:"[Summary]..."}]}` + UPDATE old: `compacted_at=NOW()` | Rebuilt: summary + last K active |

### 7.6 LLM context on each turn

```
Before IntentAgent runs:
  1. Load pydantic-ai history from session.agent_history_json
  2. Inject compacted summary via @agent.hook.before_model_request
  3. LLM sees: [Summary of old conversation] + [Last K active messages with tool calls]

This keeps context under ~2K tokens regardless of conversation length.

---

## 8. API Endpoints

**Decision:** Two endpoints. One for chat streaming (AG-UI). One for loading message history. Both under `/api/v1/conversations`.

### 8.1 POST /chat — Main chat endpoint

```python
@router.post("/{session_id}/chat", response_class=StreamingResponse)
async def chat(
    session_id: str,
    request: Request,
    agent_runner: AgentRunner = Depends(_agent_runner),
) -> StreamingResponse:
    """
    Receive user message, run pipeline, stream AG-UI events.

    Accepts: AG-UI RunAgentInput (messages, state, runId, threadId)
    Returns: SSE stream of AG-UI events (text, tools, interaction cards, chips)
    """
    # 1. Save user message to DB (hook: @agent.hook.before_run)
    # 2. Load state + context
    # 3. AgentRunner.run(state, context)
    # 4. Save assistant response to DB (hook: @agent.hook.after_run)
    # 5. Compact if needed (hook: @agent.hook.after_run)
    # 6. Stream AG-UI events via AGUIAdapter
    return StreamingResponse(
        _stream_agui_response(request, agent_runner),
        media_type="text/event-stream",
    )
```

**Request format (AG-UI RunAgentInput):**
```json
{
  "messages": [
    {"role": "user", "content": "Create a Slack workflow"},
    {"role": "assistant", "content": "Which channel?"}
  ],
  "state": {"pending_intent": {...}},
  "runId": "run_001",
  "threadId": "conv_123",
  "resume": []     // filled when user responds to a card
}
```

**Response (SSE stream):**
```
data: {"type":"TEXT_MESSAGE_START","messageId":"msg_1"}
data: {"type":"TEXT_MESSAGE_CONTENT","messageId":"msg_1","delta":"Done"}
data: {"type":"TEXT_MESSAGE_END","messageId":"msg_1"}
data: {"type":"CUSTOM","name":"suggestions","value":{"items":[...]}}
data: {"type":"RUN_FINISHED","runId":"run_001"}
```

### 8.2 Session lifecycle

**Session creation — unbounded, starts generic:**

```
1. User starts typing "hi" / "hello"  
   POST /sessions → returns {id: "sess_456", title: "New chat"}
   → Normal session, no workflow bound yet.

2. User says "create a workflow for Slack notifications"
   IntentAgent: workflow_authoring + create
   WorkflowAgent creates draft → workflow_id = "wf_789"
   POST /sessions/{id}/bind-workflow {workflow_id: "wf_789"}
   → Session is now bound to workflow "wf_789"

3. User later opens "chat about this workflow"
   Frontend fetches: GET /sessions?workflow_id=wf_789
   → Returns the existing session already bound to this workflow
   OR: GET /sessions/{id}/bootstrap → {session, workflow_id, messages, state}
```

**The bind happens mid-conversation, not at session creation:**

- Session starts unbounded (generic chat)
- When a workflow draft is created → `bind-workflow` links them
- "Chat about workflow" → fetch session by `workflow_id` (already bound)

### 8.3 Endpoint summary

| Method | Path | Purpose | Auth | Changed from V0? |
|---|---|---|---|---|
| `GET` | `/sessions` | List user's conversation sessions (paginated) | User token | No |
| `POST` | `/sessions` | Create new conversation session | User token | No |
| `GET` | `/sessions/{id}` | Get a single session | User token | No |
| `GET` | `/sessions/{id}/messages` | Load message history (paginated, cursor-based) | User token | No |
| `GET` | `/sessions/{id}/bootstrap` | Session + messages + state in one call | User token | No |
| **`POST`** | **`/sessions/{id}/chat`** | **Submit message, stream AG-UI response** | **User token** | **🆕 Replaces `submit_turn`** |
| `POST` | `/sessions/{id}/bind-workflow` | Bind a workflow to this session | User token | No |
| `GET` | `/status` | Health check | None | No |



### 8.4 What the frontend does


User types message:
    POST /sessions/{id}/chat           → stream AG-UI events
    While streaming:
      - TEXT_MESSAGE_START             → show typing indicator
      - TEXT_MESSAGE_CONTENT           → show text chunks
      - TOOL_CALL_START                → show "Running..."
      - CUSTOM{suggestions}            → show chips below response
      - CUSTOM{interaction}            → show card (form, approval, connect)
      - RUN_FINISHED                   → turn complete

User clicks chip / fills card:
    Frontend sends next POST /chat with the answer
    (either as message or as resume[] in AG-UI RunAgentInput)

