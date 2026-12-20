# Pydantic AI — Model Settings & Error Handling

How to configure model behavior (temperature, max_tokens, reasoning_effort)
and handle errors gracefully.

---

## Model Settings — basics

```python
from pydantic_ai import Agent, ModelSettings

agent = Agent(
    'openai:gpt-5-mini',
    model_settings=ModelSettings(
        temperature=0.0,         # 0 = deterministic, 1 = creative
        max_tokens=500,          # max output token limit
        top_p=0.9,               # nucleus sampling
        timeout=30.0,            # seconds before request times out
    ),
)
```

Common settings: `temperature`, `max_tokens`, `top_p`, `top_k`, `seed`, `timeout`, `frequency_penalty`, `presence_penalty`.

## Settings precedence (layered merging)

Settings merge in this order — later values override earlier ones:

1. **Model-level** — set when creating the model instance
2. **Agent-level** — set when creating the `Agent`
3. **Run-level** — passed to `agent.run()`

```python
model = OpenAIModel('gpt-5-mini', settings=ModelSettings(temperature=0.8, max_tokens=500))
agent = Agent(model, model_settings=ModelSettings(temperature=0.5))
result = await agent.run(
    'Hello',
    model_settings=ModelSettings(temperature=0.0),   # Final: temp=0.0, max_tokens=500
)
```

## Dynamic model settings (per-step)

Settings can vary per request using a lambda:

```python
agent = Agent(
    'openai:gpt-5-mini',
    model_settings=lambda ctx: ModelSettings(
        temperature=0.0 if ctx.run_step <= 1 else 0.7,
    ),
)
```

The lambda receives `RunContext` and returns `ModelSettings`. Called before each model request. `ctx.run_step` starts at 1 and increments per turn.

## OpenAI-specific: reasoning_effort

```python
from pydantic_ai.models.openai import OpenAIChatModelSettings

agent = Agent(
    'openai:gpt-5-mini',
    model_settings=OpenAIChatModelSettings(
        openai_reasoning_effort='low',
    ),
)
```

`reasoning_effort` values: `'none'`, `'minimal'`, `'low'`, `'medium'`, `'high'`. Higher values = more reasoning tokens = slower + costlier but potentially better output. Default is model-defined.

## Error handling — ModelRetry

Tell the LLM to retry a tool call when something transient fails:

```python
from pydantic_ai import ModelRetry

@agent.tool
async def fetch_data(ctx: RunContext, query: str) -> str:
    try:
        return await external_api(query)
    except TransientError:
        raise ModelRetry('API temporarily unavailable. Try again.')
        # → LLM retries the tool (same or different params)
```

`ModelRetry` is NOT a crash. It tells the LLM "that didn't work, try again." The LLM may retry with the same args or adjust them.

## Output validation errors

When `output_type` is set and the LLM produces invalid output:

```python
from pydantic_ai.exceptions import OutputValidationError

agent = Agent('openai:gpt-5-mini', output_type=MySchema, retries=3)

try:
    result = await agent.run('...')
except OutputValidationError as e:
    print(f"Failed after {e.retries} retries")
    print(f"Last output: {e.last_output}")
```

Default retries: 3. The LLM gets the validation error as context and tries to fix its output. After max retries, `OutputValidationError` is raised.

## Unexpected model behavior

```python
from pydantic_ai.exceptions import UnexpectedModelBehavior

try:
    result = await agent.run('...')
except UnexpectedModelBehavior as e:
    print(f"Model returned unexpected response: {e}")
```

This catches: content filter triggers, safety refusals, empty responses, and other unusual model behavior.

## Graceful degradation pattern

```python
try:
    result = await agent.run(prompt)
    return result.output
except OutputValidationError:
    return "I couldn't generate a valid response. Can you rephrase?"
except UnexpectedModelBehavior:
    return "Something went wrong. Please try again."
except Exception as e:
    log.error("agent_run_failed", error=str(e))
    return "An error occurred."
```

Always catch agent errors at the pipeline level. Never let an LLM error crash the application.
