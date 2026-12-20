# Pydantic AI — Testing with TestModel

How to unit test agents without making real LLM calls.
The `test` model is free, deterministic, and runs offline.

---

## Quick test — the `'test'` model

```python
from pydantic_ai import Agent

agent = Agent('test')

result = agent.run_sync('What is 2+2?')
print(result.output)     # → "success (no tool calls)"
```

The `'test'` model returns a canned response — no API call, no cost, no network. Perfect for unit tests.

## TestModel — controlling the response

```python
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

agent = Agent(
    TestModel(
        call_tools=['get_weather'],    # ← tools the LLM "calls"
        custom_result_text='Sunny!',   # ← final text output
    ),
    system_prompt='You are a weather bot.',
)

@agent.tool
async def get_weather(city: str) -> str:
    return f"Weather in {city}: 22°C"

result = agent.run_sync("What's the weather?")
print(result.output)  # → "Sunny!"
```

**`call_tools`** — list of tool names the model pretends to call (in order). These tool bodies execute normally. **`custom_result_text`** — the final output the model pretends to return.

## Testing structured output

```python
from pydantic import BaseModel

class Output(BaseModel):
    answer: str
    confidence: float

agent = Agent(
    TestModel(custom_result_args={'answer': 'Yes', 'confidence': 0.95}),
    output_type=Output,
)

result = agent.run_sync('Will it rain?')
print(result.output.answer)       # → "Yes"
print(result.output.confidence)   # → 0.95
```

`custom_result_args` provides the structured data the model should return.

## Testing tool call sequences

```python
agent = Agent(
    TestModel(
        call_tools=['find_capabilities', 'check_availability'],  # sequence
        custom_result_text='Done',
    ),
)

@agent.tool
async def find_capabilities(query: str) -> str:
    return '[{"ref":"slack.send_message","label":"Slack"}]'

@agent.tool
async def check_availability(ref: str) -> str:
    return '{"available":true,"connected":true}'

result = agent.run_sync('Is Slack available?')
# Sequence: find_capabilities runs → check_availability runs → returns "Done"
print(result.usage.tool_calls)  # → 2
```

## Testing tool interactions with custom logic

```python
class SmartTestModel(TestModel):
    async def request(self, messages, model_settings, model_request_parameters):
        # Inspect what the LLM "would have" sent
        last_msg = messages[-1]
        if 'Slack' in str(last_msg):
            return self._response(call_tools=['send_slack'], result='Sent')
        return self._response(custom_result_text='Unknown')

agent = Agent(SmartTestModel())

result = agent.run_sync('Send a Slack message')
print(result.output)  # → "Sent"
```

For complex testing scenarios, subclass `TestModel` and override `request()`.

## Full testing example

```python
import pytest
from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

class Intent(BaseModel):
    action: str
    target: str

def test_agent_classifies_correctly():
    agent = Agent(
        TestModel(custom_result_args={'action': 'delete', 'target': 'step_3'}),
        output_type=Intent,
        system_prompt='Classify user messages into actions.',
    )
    result = agent.run_sync('Remove step 3')
    assert result.output.action == 'delete'
    assert result.output.target == 'step_3'

def test_agent_calls_right_tool():
    agent = Agent(
        TestModel(call_tools=['find_capabilities']),
        system_prompt='Use tools to search capabilities.',
    )
    result = agent.run_sync('Find Slack capabilities')
    assert result.usage.tool_calls == 1
```

No API keys. No network. Instant. Deterministic.
