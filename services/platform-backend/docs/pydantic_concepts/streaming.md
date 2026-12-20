# Pydantic AI — Streaming Output & Events

How to stream agent responses token-by-token, handle structured output
incrementally, and observe agent events in real time.

---

## Stream text output

```python
async with agent.run_stream('Tell me a story') as response:
    async for text in response.stream_text():
        print(text, end='', flush=True)
        # → "Once upon" " a time" " there was" ...
```

`run_stream()` returns immediately. Tokens arrive as the LLM generates them. The `stream_text()` async iterator yields text deltas.

## Stream structured output

```python
class CityInfo(BaseModel):
    name: str
    country: str
    population: int

agent = Agent('openai:gpt-5-mini', output_type=CityInfo)

async with agent.run_stream('Tell me about Paris') as response:
    async for city in response.stream_output():
        print(city)
        # → CityInfo(name='Paris', country='France', population=0)
        # → CityInfo(name='Paris', country='France', population=2161000)
```

Pydantic validates each delta incrementally. The `CityInfo` object updates field-by-field as the LLM produces more JSON.

## Stream all events (tools, thinking, text, final output)

```python
from pydantic_ai import (
    AgentStreamEvent, FunctionToolCallEvent,
    FunctionToolResultEvent, FinalResultEvent,
    PartStartEvent, PartDeltaEvent,
)

async with agent.run_stream_events('Weather in Paris?') as events:
    async for event in events:
        if isinstance(event, PartStartEvent):
            print(f"New part: {event.part}")
        elif isinstance(event, FunctionToolCallEvent):
            print(f"Tool call: {event.part.tool_name}({event.part.args})")
        elif isinstance(event, FunctionToolResultEvent):
            print(f"Tool result: {event.part.content}")
        elif isinstance(event, FinalResultEvent):
            print(f"Final: {event.result.output}")
```

## Event type reference

| Event | When emitted |
|---|---|
| `PartStartEvent` | A new part begins (text, tool call, or thinking) |
| `PartDeltaEvent` | Content streams in (text delta, args delta, thinking delta) |
| `FunctionToolCallEvent` | LLM requests a tool execution |
| `FunctionToolResultEvent` | Tool returns a result |
| `FinalResultEvent` | First output matching the `output_type` is found |

## event_stream_handler — observer pattern

Instead of iterating events yourself, register a handler:

```python
async def my_handler(ctx: RunContext, event_stream: AsyncIterable[AgentStreamEvent]):
    async for event in event_stream:
        await send_to_frontend(event)

result = await agent.run(
    'What is the weather?',
    event_stream_handler=my_handler,
)
```

The handler runs alongside the agent. The agent continues processing while the handler streams events. This is useful for pushing events to SSE/WebSocket connections.

## Note on tool calls in streaming mode

When using `run_stream()`, if the LLM returns BOTH text and tool calls, the tool calls **will not execute** by default (end_strategy defaults to 'early'). Use `run_stream_events()` or set `end_strategy='exhaustive'` if you need all tool calls to execute.

```python
agent = Agent('openai:gpt-5-mini', end_strategy='exhaustive')
```
