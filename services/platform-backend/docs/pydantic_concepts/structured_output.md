# Pydantic AI — Structured Output & Discriminated Unions

How to force the LLM to produce valid structured data instead of free-form text.
This is the key to getting reliable, parseable output from LLMs.

---

## Why structured output

Without `output_type`, the LLM returns free-form text:
```
"Sure! The capital is Paris, and it's in France."
```

With `output_type`, the LLM MUST produce valid JSON matching a schema:
```json
{"city": "Paris", "country": "France"}
```

Pydantic validates the output. If invalid, the LLM is told what went wrong and retries automatically.

## Simple structured output

```python
from pydantic import BaseModel
from pydantic_ai import Agent

class CityInfo(BaseModel):
    city: str
    country: str

agent = Agent('openai:gpt-5-mini', output_type=CityInfo)

result = await agent.run('Tell me about Paris')
print(result.output.city)     # → "Paris"
print(result.output.country)  # → "France"
```

## Discriminated union — one of several types

When the LLM can return different shapes depending on context:

```python
from typing import Annotated, Literal
from pydantic import BaseModel, Field

class Action(BaseModel):
    kind: Literal["action"] = "action"
    operation: str

class Question(BaseModel):
    kind: Literal["clarification"] = "clarification"
    question: str

class Error(BaseModel):
    kind: Literal["blocked"] = "blocked"
    reason: str

# The union — discriminated by the `kind` field
Output = Annotated[
    Action | Question | Error,
    Field(discriminator="kind")
]

agent = Agent('openai:gpt-5-mini', output_type=Output)
result = await agent.run('What channel?')

print(result.output.kind)  # → "clarification"
# result.output is a Question instance
```

**How it works:** `Field(discriminator="kind")` tells pydantic-ai to inspect the `kind` field. The LLM sets `kind` to one of the `Literal` values. Pydantic-ai matches it to the correct Pydantic model class.

## Inheritance with a shared base

```python
class BaseIntent(BaseModel):
    intent: str = ""             # ← discriminator (overridden by subclasses)
    ready: bool = False

class CreateIntent(BaseIntent):
    intent: Literal["create"] = "create"
    description: str

class DeleteIntent(BaseIntent):
    intent: Literal["delete"] = "delete"
    target_id: str
```

Each subclass overrides `intent` with a unique `Literal`. The LLM sets `intent: "create"` → pydantic-ai validates against `CreateIntent`. This eliminates duplicated fields across schemas.

## Validation & retry flow

1. LLM generates JSON
2. Pydantic-ai attempts to parse it against the output schema
3. Success → `result.output` is a validated Pydantic instance
4. Failure → validation error sent back to LLM as context → LLM retries
5. After max retries (default 3) → `OutputValidationError` raised

```python
agent = Agent(
    'openai:gpt-5-mini',
    output_type=CityInfo,
    retries=2,       # max retries on validation failure
)
```

## Nested models

```python
class Parameter(BaseModel):
    name: str
    value: str | int

class Step(BaseModel):
    action: str
    params: list[Parameter]

agent = Agent('openai:gpt-5-mini', output_type=Step)
# LLM must produce valid nested JSON matching this schema
```
