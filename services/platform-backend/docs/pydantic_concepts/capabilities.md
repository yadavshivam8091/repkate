# Pydantic AI — Capabilities

How to bundle and compose reusable agent behavior: tools, instructions, hooks,
and model settings in one unit. Capabilities are the primary extension point.

---

## What is a capability

Instead of threading multiple arguments through `Agent()` (instructions here, model settings there, tools somewhere else), bundle related behavior into a single capability:

```python
from pydantic_ai import Agent
from pydantic_ai.capabilities import Thinking, WebSearch

agent = Agent(
    'anthropic:claude-opus-4-6',
    instructions='You are a research assistant.',
    capabilities=[
        Thinking(effort='high'),          # enables reasoning
        WebSearch(local='duckduckgo'),    # enables web search
    ],
)
```

One capability can provide: tools, lifecycle hooks, instructions, model settings, and custom model selection — all in one composable unit.

## Declarative capability (no subclass)

```python
from pydantic_ai.capabilities import Capability

refunds = Capability(
    id='refunds',
    description='Handle refund eligibility and status queries.',
    instructions='Always confirm the order ID before issuing a refund.',
)

@refunds.tool_plain
def refund_status(order_id: str) -> str:
    """Look up the refund status for an order."""
    return f'Order {order_id}: refund issued.'

agent = Agent('openai:gpt-5.2', capabilities=[refunds])
```

`Capability` bundles instructions, function tools, and toolsets without subclassing. For more complex behavior (hooks, model settings, native tools), subclass `AbstractCapability`.

## On-demand (lazy) capabilities

```python
refunds = Capability(
    id='refunds',
    description='Handle refund eligibility and status.',
    defer_loading=True,    # ← stays hidden until the model loads it
)

agent = Agent('openai:gpt-5.2', capabilities=[refunds])
# The `refunds` capability is collapsed to a one-line catalog entry.
# The model calls `load_capability('refunds')` when it needs it.
```

## Provider-adaptive tools (native + local fallback)

Several built-in capabilities support both native (provider-side) and local (your code) execution:

```python
from pydantic_ai.capabilities import WebSearch, WebFetch, MCP, ImageGeneration

agent = Agent(
    'anthropic:claude-sonnet-4-6',
    capabilities=[
        WebSearch(local='duckduckgo'),          # native when supported, DuckDuckGo fallback
        WebFetch(local=True),                   # native when supported, local fetch fallback
        ImageGeneration(fallback_model='openai-responses:gpt-5.4'),  # subagent fallback
        MCP('https://mcp.example.com/api'),     # local by default; native=True for native
    ],
)
```

**How it works:** The capability checks if the model provider supports the feature natively. If yes → provider does the work (server-side). If no → your code does it (local fallback).

## Lifecycle hooks (via subclassing)

For hooks, model settings, and custom behavior:

```python
from pydantic_ai.capabilities import AbstractCapability

class RateLimiter(AbstractCapability):
    def __init__(self, max_requests: int):
        self.max = max_requests
        self.count = 0

    async def before_model_request(self, ctx, request):
        if self.count >= self.max:
            raise RuntimeError(f"Rate limit: {self.max} requests")
        self.count += 1
        return request
```

Hook methods: `before_run`, `after_run`, `before_model_request`, `after_model_request`, `before_tool_call`, `after_tool_call`, `on_error`.

## Built-in capability reference

| Capability | What it provides |
|---|---|
| `Thinking(effort)` | Enables model reasoning at configurable effort |
| `WebSearch(local=...)` | Web search — native or local |
| `WebFetch(local=...)` | URL fetching — native or local |
| `ImageGeneration(fallback_model=)` | Image generation |
| `MCP(url)` | MCP server connection |
| `Instrumentation()` | OpenTelemetry/Logfire tracing |
| `SelectModel(callable)` | Static or per-step model selection |
| `Hooks()` | Decorator-based lifecycle hook registration |
| `NativeTool(tool)` | Register a native tool |
| `ProcessHistory(processor)` | Wraps a history processor |
| `RaiseContentFilterError()` | Raises error on content filter |
| `HandleDeferredToolCalls(handler)` | Resolve deferred tool calls inline |

## Agent specs (YAML/JSON)

Capabilities with the "spec" attribute can be loaded from config files:

```yaml
agent:
  model: openai:gpt-5.2
  capabilities:
    - type: thinking
      effort: high
    - type: web_search
      local: duckduckgo
```

Not all capabilities serialize to YAML. Callable-based ones are Python-only.
