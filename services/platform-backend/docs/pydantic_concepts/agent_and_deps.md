# Pydantic AI — Agent & Dependency Injection

How to create a pydantic-ai Agent, inject typed dependencies, and add
static/dynamic instructions. The Agent is the primary interface for LLM interaction.

---

## Minimal Agent

```python
from pydantic_ai import Agent

agent = Agent('openai:gpt-5-mini')

result = await agent.run('What is 2+2?')
print(result.output)  # → "4"
```

The `Agent` wraps an LLM model. `agent.run()` sends a prompt and returns a result.

## Agent with typed dependencies

Pass dependencies (DB connections, API clients, config) through `deps_type`:

```python
from dataclasses import dataclass
from pydantic_ai import Agent, RunContext

@dataclass
class Deps:
    api_key: str
    account_id: str

agent = Agent[Deps, str](
    'openai:gpt-5-mini',
    deps_type=Deps,
    system_prompt='You are a helpful assistant.',
)

deps = Deps(api_key='sk-...', account_id='acct_123')
result = await agent.run('Hello!', deps=deps)
```

`Agent[Deps, str]` — the first generic is the dependency type injected via `deps=`, the second is the output type (default `str`). Dependencies are accessible in tools and instructions via `ctx.deps`.

## Static instructions (loaded once)

```python
agent = Agent(
    'openai:gpt-5-mini',
    instructions='Be concise. Reply in one sentence.',
)
```

Static instructions are known at code time. They don't change between runs.

## Dynamic instructions (evaluated per-run)

```python
@agent.instructions
async def add_context(ctx: RunContext[Deps]) -> str:
    return f"Current account: {ctx.deps.account_id}"
```

Dynamic instructions run on every `agent.run()` call. They have access to injected dependencies via `ctx.deps` and can pull runtime state (current user, timestamp, etc.).

## system_prompt vs instructions

| | `system_prompt` | `instructions` |
|---|---|---|
| Persists in `message_history` | Yes | No |
| Redundant on multi-agent exchanges | Possibly | No |
| When to use | Cross-agent context | Most cases |

**Rule:** Use `instructions` by default. Use `system_prompt` only when prompts from previous agents must be preserved in conversation history.

## Running the agent — 4 modes

```python
# 1. Async — full result
result = await agent.run('Hello')

# 2. Sync — full result
result = agent.run_sync('Hello')

# 3. Stream text token-by-token
async with agent.run_stream('Hello') as response:
    async for text in response.stream_text():
        print(text, end='')

# 4. Stream all events (tools, thinking, output)
async with agent.run_stream_events('Hello') as events:
    async for event in events: ...
```

## Model settings — controlling LLM behavior

```python
from pydantic_ai import Agent, ModelSettings

agent = Agent(
    'openai:gpt-5-mini',
    model_settings=ModelSettings(
        temperature=0.0,        # deterministic output
        max_tokens=500,         # limit response length
    ),
)
```

Settings cascade: model-level → agent-level → run-level, with later values overriding earlier. Dynamic settings (lambda receiving `RunContext`) are re-evaluated before each model request.
