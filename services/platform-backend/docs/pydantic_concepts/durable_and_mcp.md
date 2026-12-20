# Pydantic AI — Durable Execution & MCP

Durable execution preserves agent progress across failures. MCP connects agents to external tools.

---

## Durable Execution

Agents that survive crashes, restarts, and long waits. Built on DBOS, Temporal, or Prefect.

```python
from pydantic_ai.durable_exec.dbos import DBOSDurability

agent = Agent(
    'openai:gpt-5-mini',
    capabilities=[DBOSDurability()],
)

# Agent survives: crashes, redeploys, hour-long HITL waits
# State is persisted. Tool calls are checkpointed.
```

| Framework | Install | Use when |
|---|---|---|
| DBOS | `pydantic-ai-slim[dbos]` | Postgres-based, simple setup |
| Temporal | `pydantic-ai-slim[temporal]` | Complex workflows, existing Temporal infra |
| Prefect | `pydantic-ai-slim[prefect]` | Data pipelines, existing Prefect infra |

**How it works:** Each tool call is wrapped in a checkpoint. On crash, completed tool calls are replayed from the checkpoint. Unfinished tool calls are re-executed. HITL gates (waiting for user) survive restarts.

## MCP (Model Context Protocol)

Connect agents to external tools via MCP servers:

```python
from pydantic_ai.capabilities import MCP

agent = Agent(
    'anthropic:claude-sonnet-4-6',
    capabilities=[
        MCP('https://mcp.example.com/api'),   # connect to remote MCP server
    ],
)
# Agent now has access to all tools exposed by the MCP server
```

**How it works:** The MCP server exposes tools. Pydantic-ai auto-discovers them and registers them with the agent. The LLM calls them like any other tool. Transport (HTTP/SSE/stdio) is auto-detected from the URL.

```python
# Local MCP server (runs in your process)
MCP('./my_mcp_server.py')

# Remote MCP server (over HTTP)
MCP('https://tools.example.com/mcp')

# Force local even when native MCP is supported
MCP('https://mcp.example.com/api', native=False)
```
