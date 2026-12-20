# Pydantic AI — AG-UI Integration

How to expose a pydantic-ai agent via the AG-UI protocol for frontend streaming.
Supports messages, state, tools, tool approval, and custom events.

---

## Quick start (FastAPI)

```python
from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import Response
from pydantic_ai import Agent
from pydantic_ai.ui.ag_ui import AGUIAdapter

agent = Agent('openai:gpt-5.2', instructions='Be helpful.')

app = FastAPI()

@app.post('/')
async def run_agent(request: Request) -> Response:
    return await AGUIAdapter.dispatch_request(request, agent=agent)
```

That's it. The endpoint streams AG-UI events (SSE) to the frontend. Install: `uv add 'pydantic-ai-slim[ag-ui]'`

## How it works

```
Frontend → POST / (AG-UI RunAgentInput)
  → AGUIAdapter converts to pydantic-ai messages
  → agent.run_stream_events()
  → AGUIAdapter converts pydantic-ai events to AG-UI events
  → SSE stream → Frontend renders
```

## State management

Share state between UI and agent:

```python
from pydantic_ai.ui import StateDeps

class DocState(BaseModel):
    document: str = ''

agent = Agent(
    'openai:gpt-5.2',
    deps_type=StateDeps[DocState],
)
deps = StateDeps(DocState())

@app.post('/')
async def run_agent(request: Request) -> Response:
    return await AGUIAdapter.dispatch_request(request, agent=agent, deps=deps)
```

`StateDeps` validates the incoming state against your Pydantic model. State syncs between UI and agent automatically.

## Tool approval (HITL interrupts)

```python
from pydantic_ai.tools import DeferredToolRequests

agent = Agent('openai:gpt-5.2', output_type=[str, DeferredToolRequests])

@agent.tool_plain(requires_approval=True)
def delete_file(path: str) -> str:
    return f'deleted {path}'

# AG-UI interaction:
# 1. Agent calls delete_file → RUN_FINISHED with interrupt outcome
# 2. Client shows approval UI
# 3. User approves → client sends resume[]
# 4. Agent re-executes tool → TOOL_CALL_RESULT
```

## Custom events from tools

```python
from ag_ui.core import CustomEvent, EventType
from pydantic_ai import ToolReturn

@agent.tool_plain
async def notify() -> ToolReturn:
    return ToolReturn(
        return_value='Done',
        metadata=[CustomEvent(type=EventType.CUSTOM, name='notify', value='sent')],
    )
```

## System prompt ownership

```python
# Server-owned (default): agent's system_prompt is authoritative
AGUIAdapter.dispatch_request(request, agent=agent)

# Client-owned: frontend sends the system prompt
AGUIAdapter.dispatch_request(request, agent=agent, manage_system_prompt='client')
```

## Standalone (no FastAPI)

```python
from starlette.applications import Starlette
from starlette.routing import Route

async def run_agent(request):
    return await AGUIAdapter.dispatch_request(request, agent=agent)

app = Starlette(routes=[Route('/', run_agent, methods=['POST'])])
```
