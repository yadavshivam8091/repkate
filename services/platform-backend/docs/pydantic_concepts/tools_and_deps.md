# Pydantic AI — Function Tools

How to register tools, flow dependencies through `RunContext`, and design tool files.
Tools let the LLM call your functions to fetch data or take actions during generation.

---

## @agent.tool — tools with context

```python
from pydantic_ai import Agent, RunContext

agent = Agent('openai:gpt-5-mini')

@agent.tool
async def get_weather(ctx: RunContext[None], city: str) -> str:
    """Get the current weather for a city."""
    return f"Weather in {city}: sunny, 22°C"
```

The function name becomes the tool name. The docstring becomes the tool description sent to the LLM. Parameters (except `ctx`) become the tool's JSON Schema.

## @agent.tool_plain — tools without context

```python
@agent.tool_plain
def roll_dice() -> int:
    """Roll a six-sided die and return the result."""
    return random.randint(1, 6)
```

Use `tool_plain` when the tool doesn't need injected dependencies. No `RunContext` parameter. Works for both async and sync functions.

## Tools with injected dependencies

```python
@dataclass
class Deps:
    api_key: str

agent = Agent[Deps, str]('openai:gpt-5-mini', deps_type=Deps)

@agent.tool
async def get_weather(ctx: RunContext[Deps], city: str) -> str:
    """Get weather. Requires API key from deps."""
    return await weather_api(ctx.deps.api_key, city)

deps = Deps(api_key='sk-...')
result = await agent.run('Weather in London?', deps=deps)
```

`RunContext[Deps]` carries the injected dependencies. `ctx.deps` gives access to all values. `RunContext` also exposes `ctx.usage` (token usage so far), `ctx.retry` (retry count), and `ctx.tool_call_id`.

## Registering tools via constructor (not decorator)

```python
def roll_dice() -> str:
    """Roll a six-sided die."""
    return str(random.randint(1, 6))

def get_player(ctx: RunContext[str]) -> str:
    """Get the player's name."""
    return ctx.deps

agent = Agent(
    'openai:gpt-5-mini',
    deps_type=str,
    tools=[roll_dice, get_player],   # ← register as list
)
```

Pydantic-ai inspects function signatures. If the first parameter is `RunContext`, it gets injected. Otherwise, all parameters become tool args.

## Tool schema from docstrings

Parameters and their descriptions are extracted directly from docstrings:

```python
@agent.tool_plain(docstring_format='google', require_parameter_descriptions=True)
def send_message(
    channel: str,              # → "channel: The Slack channel name"
    message: str,              # → "message: The text to send"
    urgent: bool = False,      # → "urgent: Whether to mark as urgent"
) -> str:
    """Send a message to a Slack channel.

    Args:
        channel: The Slack channel name (e.g., #alerts).
        message: The message text to send.
        urgent: If True, mark as urgent.
    """
```

Griffe extracts parameter descriptions from Google, NumPy, and Sphinx style docstrings. The format is auto-detected. Set `docstring_format` explicitly if needed. Set `require_parameter_descriptions=True` to enforce every parameter has a description.

## Single-parameter tool optimization

If a tool has exactly one non-`ctx` parameter and it's a Pydantic model or dataclass, the schema is simplified:

```python
class SendInput(BaseModel):
    channel: str
    message: str

@agent.tool_plain
def send_message(input: SendInput) -> str:
    """Send a message to a channel."""
    return f"Sent to {input.channel}"

# LLM sees: {name: "send_message", params: {channel: string, message: string}}
```

## Tool return types

| Return type | LLM sees | When to use |
|---|---|---|
| `str` | Raw text | Most common. Encode complex data as JSON strings. |
| Pydantic model | JSON schema | When the LLM needs structured data from the tool. |
| `None` | Nothing | Fire-and-forget side effects. |

## Port pattern — separate contracts from tools

Tools should be THIN — they call a port (interface). The port implementation contains the actual logic:

```python
# ports/weather.py — interface contract
class WeatherPort(Protocol):
    async def get_forecast(self, city: str) -> str: ...

# tools/weather_tools.py — thin LLM wrapper
def register(registrar):
    @registrar.tool(name="get_forecast")
    async def get_forecast(ctx: RunContext[Deps], city: str) -> str:
        return await ctx.deps.ports.weather.get_forecast(city)

# services/weather.py — actual implementation
class WeatherService:
    async def get_forecast(self, city: str) -> str:
        return await http_client.get(f"/weather?city={city}")
```

**Why:** The LLM doesn't need to know the implementation. Tools can be swapped for testing. Ports document the contract.

## How tool execution flows

```
1. User: "What's the weather in London?"
2. Agent sends prompt + tool schemas to LLM
3. LLM decides to call: get_weather(city="London")
4. pydantic-ai calls the function → returns "Sunny, 22°C"
5. Tool result sent back to LLM as context
6. LLM uses the result in its final response: "It's sunny and 22°C"
```

The LLM may call multiple tools in sequence. Each call is a round-trip: LLM → tool → result → LLM → (next tool or final output).

## Injecting follow-up messages from tools

A tool can push extra context into the conversation for the LLM to react to:

```python
@agent.tool
async def alert(ctx: RunContext[None], message: str) -> None:
    """Fire an alert and notify the LLM."""
    await ctx.enqueue("Alert triggered. The user should be notified.")
    # → LLM sees this as a system message in the next turn
```

## See also

- [Advanced Tool Features](https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/) — custom schemas, dynamic tools, retries
- [Toolsets](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/) — managing collections of tools
- [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/) — HITL approval
