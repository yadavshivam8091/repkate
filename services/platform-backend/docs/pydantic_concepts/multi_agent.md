# Pydantic AI — Multi-Agent Patterns

How to compose multiple agents together: delegation, hand-off, graphs, and deep agents.
Five levels of complexity, from single-agent to fully autonomous.

---

## Level 1: Single agent (baseline)

```python
agent = Agent('openai:gpt-5-mini')
result = await agent.run('What is 2+2?')
```

Most of the docs cover this. One agent, one task.

## Level 2: Agent delegation (agent calls agent via tool)

A "parent" agent delegates work to a "child" agent through a tool. The parent resumes control after the child finishes:

```python
joke_selection_agent = Agent('openai:gpt-5.2', name='parent')
joke_generation_agent = Agent('google:gemini-3-flash', name='child', output_type=list[str])

@joke_selection_agent.tool
async def joke_factory(ctx: RunContext, count: int) -> list[str]:
    r = await joke_generation_agent.run(
        f'Generate {count} jokes.',
        usage=ctx.usage,    # ← child's usage counts toward parent
    )
    return r.output

result = await joke_selection_agent.run('Tell me a joke.')
# parent → joke_factory(tool) → child → jokes → parent → selects best → returns
```

**Key:** The child agent is called from within a tool. Usage from the child is added to the parent via `usage=ctx.usage`. Both agents can share the same dependencies or have different ones.

## Level 3: Programmatic hand-off (code decides which agent runs next)

Application code (not an LLM) decides which agent to call. Common with HITL flows:

```python
flight_agent = Agent('openai:gpt-5.2', output_type=FlightDetails | Failed)
seat_agent = Agent('openai:gpt-5.2', output_type=SeatPreference | Failed)

async def find_flight(usage):
    """Ask user for flight, call agent, retry if agent can't parse."""
    history = None
    for _ in range(3):
        prompt = input('Where to fly? ')
        result = await flight_agent.run(prompt, message_history=history, usage=usage)
        if isinstance(result.output, FlightDetails):
            return result.output
        history = result.all_messages()  # retry with context

async def main():
    usage = RunUsage()
    flight = await find_flight(usage)
    seat = await find_seat(usage)
    print(f'Flight {flight.flight_number}, seat {seat.row}{seat.seat}')
```

**Key:** The agents don't call each other. Code controls flow. Use `message_history` to pass conversation context between agents. Use unions like `FlightDetails | Failed` so the agent can signal "I couldn't do it."

## Level 4: Graph-based control flow

For complex, non-linear workflows, Pydantic AI supports [pydantic-graph](https://pydantic.dev/docs/ai/graph/graph/):

```python
from pydantic_graph import Graph, BaseNode, End

class ResearchNode(BaseNode): ...
class DraftNode(BaseNode): ...
class ReviewNode(BaseNode): ...

# Define state machine with conditional edges
# Nodes are agents or functions
```

Graphs are useful when: the sequence can't be pre-determined at code time, you need branching logic, or you need checkpoint/resume capability.

## Level 5: Deep agents (autonomous)

Agents that combine multiple capabilities: planning, file I/O, task delegation, sandboxed code execution, context compaction, and HITL. These are the most complex. The [Pydantic AI Harness](https://pydantic.dev/docs/ai/harness/) provides many of these building blocks.

## When to use each

| If you need | Use |
|---|---|
| One task, one agent | Single agent |
| Agent to call another agent mid-task | Agent delegation |
| Code to control which agent runs next | Programmatic hand-off |
| Complex branching / checkpoint / resume | Pydantic graph |
| Planning + file I/O + code exec + delegation | Deep agent |

## Observing multi-agent systems

```python
import logfire
logfire.configure()
logfire.instrument_pydantic_ai()
```

Logfire shows: which agent handled each request, delegation decisions, end-to-end latency per agent, token usage per agent, and full-stack traces across languages via OpenTelemetry.
