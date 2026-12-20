# Pydantic AI — Deferred Tools (HITL Approval)

How to pause tool execution and wait for human approval before proceeding.
Used for risky, irreversible, or expensive actions.

---

## Basic deferred tool

```python
from pydantic_ai import Agent, RunContext

agent = Agent('openai:gpt-5-mini')

@agent.tool(requires_approval=True)    # ← requires human OK
async def delete_workflow(ctx: RunContext, workflow_id: str) -> str:
    """Delete a workflow. REQUIRES APPROVAL."""
    return f"Deleted workflow {workflow_id}"

result = agent.run_sync('Delete workflow wf_123')
# Tool does NOT execute yet.
# result.needs_deferred_tool_call() → True
# System shows approval card to user.
```

The tool is registered as `requires_approval=True`. When the LLM calls it, execution pauses. The system must explicitly approve or deny before the tool body runs.

## Approving / Denying

```python
from pydantic_ai.tools import DeferredToolResults, ToolApproved, ToolDenied

# User clicks "Approve":
deferred = DeferredToolResults(
    approvals={'tool_call_001': ToolApproved()}
)
result = agent.run_sync(
    'Delete workflow wf_123',
    deferred_results=deferred,
)
# → Tool runs → returns result

# User clicks "Deny":
deferred = DeferredToolResults(
    approvals={'tool_call_001': ToolDenied()}
)
result = agent.run_sync(
    'Delete workflow wf_123',
    deferred_results=deferred,
)
# → Tool does NOT run → denial recorded in history
```

The `tool_call_id` is the unique ID pydantic-ai assigns to each tool call. You get it from `result.deferred_tool_call.tool_call_id`.

## Inspecting deferred calls

```python
result = agent.run_sync('Delete workflow wf_123')

if result.needs_deferred_tool_call():
    call = result.deferred_tool_call
    print(f"Tool: {call.tool_name}")         # → "delete_workflow"
    print(f"Args: {call.args}")              # → {"workflow_id": "wf_123"}
    print(f"ID: {call.tool_call_id}")        # → "tool_call_001"

# Multiple deferred calls in one run
for call in result.deferred_tool_calls():
    print(call.tool_name)
```

## Conditional approval

```python
@agent.tool(
    requires_approval=lambda ctx, **kwargs: kwargs.get('amount', 0) > 1000
)
async def send_money(ctx: RunContext, amount: int, to: str) -> str:
    """Send money. Requires approval if amount > $1000."""
    return f"Sent ${amount} to {to}"

# send_money(amount=500, to="Alice")  → executes immediately
# send_money(amount=5000, to="Bob")   → requires approval
```

The `requires_approval` callback receives the run context and the tool's parameters. Return `True` to require approval, `False` to execute immediately.

## How the full flow works

```
1. LLM calls: delete_workflow(wf_123)
2. Pydantic-ai: tool has requires_approval=True → pause
3. result.needs_deferred_tool_call() → True
4. System shows: "Allow delete_workflow(wf_123)?"
5a. User approves → ToolApproved() → tool runs → returns result
5b. User denies   → ToolDenied() → tool skipped → denial in history
6. Agent continues or finishes
```
