# Pydantic AI — Messages & Conversation History

How to manage multi-turn conversations, pass message history between runs,
and build stateful chat agents.

---

## Single-turn (stateless)

```python
agent = Agent('openai:gpt-5-mini')

result1 = await agent.run('What is Paris?')
result2 = await agent.run('What was that again?')
# result2 has NO memory of result1 — each run is independent
```

## Multi-turn with `message_history`

Chain runs by passing messages from the previous run:

```python
# Run 1
result1 = await agent.run('Who was Albert Einstein?')
print(result1.output)  # → "Albert Einstein was a German-born physicist."

# Run 2 — pass history so model knows context
result2 = await agent.run(
    'What was his most famous equation?',
    message_history=result1.new_messages(),
)
print(result2.output)  # → "E = mc²"
```

`result.new_messages()` returns the full `ModelRequest + ModelResponse + tool calls` from the exchange. The next run's LLM reads this history and understands "his" refers to Einstein.

## Carrying conversation across multiple agents

```python
# Agent A answers
result_a = await agent_a.run('What is the weather in Paris?')

# Agent B continues with Agent A's context
result_b = await agent_b.run(
    'Convert that to Fahrenheit',
    message_history=result_a.new_messages(),
)
```

## Message types

The conversation is composed of typed message objects:

```python
from pydantic_ai.messages import ModelRequest, ModelResponse, UserPromptPart, TextPart

# User request
request = ModelRequest(parts=[UserPromptPart(content='Hello')])

# LLM response
response = ModelResponse(parts=[TextPart(content='Hi there!')])

# Tool call within a response
tool_part = ToolCallPart(tool_name='search', args={'query': 'weather'})

# Tool result (sent back to LLM)
result_part = ToolReturnPart(tool_name='search', content='Sunny, 22°C')
```

## conversation_id — grouping runs

```python
result = await agent.run(
    'Hello',
    conversation_id='conv_123',
)
result2 = await agent.run(
    'What did I just say?',
    conversation_id='conv_123',
    message_history=result.new_messages(),
)
```

`conversation_id` is an arbitrary string you provide to group related runs. Pydantic-ai doesn't persist anything — it's just a label for observability and your own tracking.

## system_prompt vs instructions

Both set the AI's behavior. The difference is whether they persist in message history:

```python
# system_prompt — persists in message_history across runs
agent = Agent(..., system_prompt='Be helpful.')
# When passing message_history → old system prompts are included.

# instructions — only for CURRENT agent, not carried in history
agent = Agent(..., instructions='Be helpful.')
# When passing message_history → only current instructions are sent.
```

| Use case | Use |
|---|---|
| Same agent across runs | `instructions` |
| Different agents sharing history | `system_prompt` (if prompts should carry) |

**Rule:** Use `instructions` by default. It's cleaner for most cases.

## Dynamic instructions (re-evaluated every turn)

```python
@agent.instructions
async def add_context(ctx: RunContext[Deps]) -> str:
    return f"Account: {ctx.deps.account_id} | Date: {date.today()}"
```

Dynamic instructions have access to injected dependencies. They're re-evaluated on every `agent.run()` call, so they can pull current state.
