# Pydantic AI — Results, Usage & Cost Tracking

How to access the output, track token consumption, and calculate costs
for LLM calls.

---

## RunResult — accessing the output

```python
result = await agent.run('What is 2+2?')

# Text output
print(result.output)                # → "4"

# Structured output (when output_type is set)
print(result.output.field_name)     # → Pydantic model attribute

# Raw JSON of the output
print(result.output_json)           # → '{"answer": "4"}'

# All messages from the exchange
for msg in result.new_messages():
    print(msg)
```

## Usage — token tracking

```python
result = await agent.run('What is 2+2?')

usage = result.usage
print(usage.input_tokens)           # → 42
print(usage.output_tokens)          # → 8
print(usage.requests)               # → 1 (number of LLM calls)
print(usage.tool_calls)             # → 0
```

`result.usage` returns a `RunUsage` object. It accumulates across the entire run — including retries and multiple tool calls.

## Usage during a run (via tool)

```python
@agent.tool
async def my_tool(ctx: RunContext):
    usage = ctx.usage                # cumulative so far
    print(f"Tokens used: {usage.input_tokens} in / {usage.output_tokens} out")
```

`ctx.usage` is updated after each LLM request. Tools can read it to implement budget-aware behavior.

## Usage limits — controlling cost

```python
from pydantic_ai import UsageLimits, UsageLimitExceeded

try:
    result = await agent.run(
        'Write a long essay',
        usage_limits=UsageLimits(
            output_tokens_limit=500,     # max output tokens
            request_limit=5,             # max LLM requests (turns)
            tool_calls_limit=10,         # max tool executions
        ),
    )
except UsageLimitExceeded as e:
    print(f"Budget exceeded: {e}")
```

Limits apply per `agent.run()` call. They're checked before each request and tool execution.

## Model info

```python
result = await agent.run('Hello')

print(result.model_name)             # → "gpt-5-mini"
print(result.timestamp)              # → datetime of completion
print(result.duration_ms)            # → 1234.5
```

## Cost calculation

Pydantic-ai doesn't calculate dollar costs (pricing varies per provider). You calculate costs from `usage` + known pricing:

```python
PRICING = {"gpt-5-mini": (0.15, 0.60)}  # input, output per 1M tokens

def cost(model: str, usage) -> float:
    in_price, out_price = PRICING.get(model, (0, 0))
    return (usage.input_tokens / 1_000_000 * in_price +
            usage.output_tokens / 1_000_000 * out_price)

print(f"Cost: ${cost(result.model_name, result.usage):.5f}")
```
