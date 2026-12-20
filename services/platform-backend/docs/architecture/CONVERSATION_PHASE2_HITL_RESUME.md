# Phase 2 — Fix the compose-freeze bug (unify HITL resume)

Status: **ready to execute after Phase 1 lands** (targets the new `application/` layer).
Owner: BE (Codex). No FE change required.

## The bug (verified in current code)

Create a workflow from the composer → it asks a clarification ("Which SMS
provider?") → user answers → **the workflow never resumes; it hangs on the
typing indicator forever.**

## Root cause (traced end-to-end)

The clarification is an **orchestration-job–level** gate, and the chat submit
path doesn't know how to resume it:

1. Composer returns `ClarificationRequest` → `ClarifyNode.execute` (graph/nodes.py:104)
   calls `interrupt(kind="select", prompt=question, options=[{label,value}])`,
   moving the job to `awaiting_input` and emitting `interaction_required`.
2. `agui_translator` turns that into a `CUSTOM{name:"interaction"}` frame
   (agui_translator.py:240) carrying `workflow_id` + the gate. It reaches the
   session as a **frame** via the internal push — it is NOT written to
   `session.pending_action_json`.
3. FE renders the gate and, on answer, POSTs `/conversations/sessions/{id}/submit`
   `{type:"interaction", interaction_id, value}`.
4. `_submit_interaction` checks `_is_agent_hitl(gate)`, which only matches the
   **chat-engine tool-approval** shape (`kind == "agent_tool_approval"`). A compose
   clarification doesn't match → it takes the fallback branch: persists the answer
   as a text message, clears pending, and **never resumes the job**.
5. The job sits in `awaiting_input` forever. ✗

Meanwhile the correct resume path **already exists and is unused from chat**:
`POST /workflows/{workflow_id}/continue` with `{clarifications: [answer]}` →
`continue_workflow` → publishes a `continue` command → `_merge_clarifications`
(orchestrator.py:74) folds the answer into the job's `CompositionInput` → a fresh
compose runs with the answer applied.

## The fix (BE only — lands in the Phase-1 structure)

Unify on **`session.pending_interaction` carrying a resume descriptor**, so the
one submit endpoint routes every answer to the right resumer.

### 1. Make orchestration gates durable on the session
In `stream/ingress.py` (the relocated `handle_push_ingress`): when ingesting a
`CUSTOM{name:"interaction"}` frame that carries a `workflow_id` (orchestration
origin), also set on the session:
```python
pending_interaction = {
    "interaction_id": gate["interaction_id"],
    "kind": gate["kind"],            # "select" | "connect_ref" | ...
    "prompt": gate.get("prompt"),
    "options": gate.get("options"),
    "resume": {"target": "orchestration", "workflow_id": workflow_id},
}
```
(Chat-engine tool-approval gates keep setting their own `pending_action_json`
with `resume.target == "chat_engine"` — or map the existing shape to this one.)

### 2. Route the answer in `application/interaction_service.py` (InteractionSubmitService)
Replace the `_is_agent_hitl` boolean with a router on `pending_interaction.resume.target`:
- `"orchestration"` → extract the answer value(s) from `req.value` (for a `select`
  gate that's the chosen `value`; reuse the existing `_interaction_response_text`
  value-extraction logic) → call a new typed port
  `OrchestrationContinuePort.continue_workflow(workflow_id, clarifications=[answer])`
  → record the readable answer as a user message → clear `pending_interaction`.
- `"chat_engine"` → the existing pydantic-ai deferred-tool resume (unchanged).

### 3. Typed port (ports & adapters, matches the house pattern)
`OrchestrationContinuePort` (Protocol) in conversation_service, adapter delegating
to `workflow_api_service`'s continue service (or an internal call to
`POST /workflows/{id}/continue`). Wire it in `module.py` like the other clients.

## Why this is also the clean design
This is exactly the "one durable `pending_interaction`, submit routes to the
right resumer" model from CONVERSATION_SERVICE_REDESIGN.md §5. After it, a
dropped answer is **structurally impossible** — the submit handler always knows
how to resume because the session says so.

## Verification
- Unit: answer a compose `select` clarification → assert `OrchestrationContinuePort`
  called with `clarifications=[answer]` + `pending_interaction` cleared + answer
  message recorded. Answer a chat-engine approval → existing resume path still used.
- `.venv/bin/pytest tests/unit -q` stays green; ruff + mypy clean.
- **Live E2E (needs browser):** compose → clarification → answer → workflow JSON
  appears (no freeze). This is the acceptance test the user has been hitting.

## Scope / ownership
- BE only (Codex). FE unchanged — it already sends `{interaction_id, value}`; the
  BE now routes it correctly.
- Do NOT start until Phase 1 (application/ split) is committed — this edits
  `application/interaction_service.py` + `stream/ingress.py`, which Phase 1 creates.
