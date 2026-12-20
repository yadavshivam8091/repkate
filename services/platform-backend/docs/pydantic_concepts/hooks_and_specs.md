# Pydantic AI — Hooks & Agent Specs

Lifecycle hooks for intercepting agent behavior, and YAML/JSON agent configuration.

---

## Lifecycle hooks

Intercept the agent at specific points in the execution cycle:

```python
from pydantic_ai.capabilities import Hooks

agent = Agent('openai:gpt-5-mini', capabilities=[Hooks()])

@agent.hook.before_run
async def log_start(ctx, messages):
    print(f"Starting run with {len(messages)} messages")

@agent.hook.after_run  
async def log_end(ctx, result):
    print(f"Run complete: {result.output[:50]}...")

@agent.hook.before_model_request
async def add_header(ctx, request):
    request.custom_headers = {"X-Trace-Id": str(ctx.run_id)}

@agent.hook.after_model_request
async def log_latency(ctx, request, response):
    print(f"Latency: {response.duration_ms}ms")

@agent.hook.before_tool_call
async def validate_args(ctx, tool_call):
    if tool_call.tool_name == "delete" and not ctx.state.get('confirmed'):
        raise ValueError("Must confirm before delete")

@agent.hook.after_tool_call
async def log_tool(ctx, tool_call, result):
    print(f"Tool {tool_call.tool_name} returned: {result[:100]}")
```

## Available hooks

| Hook | When |
|---|---|
| `before_run` | Agent run starts |
| `after_run` | Agent run completes |
| `before_model_request` | Before each LLM request |
| `after_model_request` | After each LLM response |
| `before_tool_call` | Before each tool executes |
| `after_tool_call` | After each tool completes |
| `on_error` | Exception occurs |

## Agent Specs (YAML/JSON)

Define agents in config files instead of Python code:

```yaml
# agent.yaml
model: openai:gpt-5-mini
name: support_agent
instructions: You are a helpful support agent.
tools:
  - name: get_order
    module: myapp.tools.orders
    function: get_order_status
  - name: refund
    module: myapp.tools.refunds
    function: process_refund
output_type:
  kind: pydantic
  module: myapp.schemas
  class: SupportResponse
capabilities:
  - type: thinking
    effort: high
model_settings:
  temperature: 0.0
  max_tokens: 500
```

```python
from pydantic_ai import Agent

agent = Agent.from_yaml('agent.yaml')
# or: Agent.from_json('agent.json')
# or: Agent.from_spec(spec_dict)
```

**When to use specs:** Rapid prototyping without code changes. Multi-tenant systems with per-tenant agent configs. Non-developer prompt tuning.
