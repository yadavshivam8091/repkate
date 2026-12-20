# Pydantic AI — Pydantic Graph (State Machines)

How to build type-safe state machines for complex agent workflows.
Use only when agent delegation or programmatic hand-off isn't enough.

---

## When to use graphs

Graphs are for complex, non-linear workflows. If you can solve it with agent delegation or programmatic hand-off, do that first.

## Basic graph — nodes and edges

```python
from dataclasses import dataclass
from pydantic_graph import BaseNode, End, GraphBuilder, GraphRunContext, StepContext

@dataclass
class DivisibleBy5(BaseNode[None, None, int]):
    foo: int

    async def run(self, ctx: GraphRunContext) -> Increment | End[int]:
        if self.foo % 5 == 0:
            return End(self.foo)        # stop, return result
        return Increment(self.foo)

@dataclass
class Increment(BaseNode):
    foo: int

    async def run(self, ctx: GraphRunContext) -> DivisibleBy5:
        return DivisibleBy5(self.foo + 1)

g = GraphBuilder(input_type=int, output_type=int)

@g.step
async def start(ctx: StepContext[None, None, int]) -> DivisibleBy5:
    return DivisibleBy5(ctx.inputs)

g.add(g.node(DivisibleBy5), g.node(Increment), g.edge_from(g.start_node).to(start))
graph = g.build()

result = await graph.run(inputs=4)  # → 5
```

**How it works:** Each node's `run()` return type defines the outgoing edges. `End(value)` stops the graph. The builder infers the graph structure from type hints.

## Stateful graphs

Pass state that gets mutated as nodes run:

```python
@dataclass
class MachineState:
    balance: float = 0.0
    product: str | None = None

@dataclass
class InsertCoin(BaseNode[MachineState]):
    async def run(self, ctx: GraphRunContext[MachineState]) -> Purchase:
        amount = float(input('Insert coins: '))
        ctx.state.balance += amount     # ← mutate state
        return Purchase()

@dataclass  
class Purchase(BaseNode[MachineState, None, None]):
    async def run(self, ctx: GraphRunContext[MachineState]) -> End | InsertCoin:
        if ctx.state.balance >= 1.50:
            return End(None)
        return InsertCoin()

g = GraphBuilder(state_type=MachineState)
# ...
state = MachineState()
await graph.run(state=state)
print(state.balance)  # accumulated across nodes
```

## GenAI agent graphs

Nodes can be pydantic-ai agents:

```python
@dataclass
class WriteEmail(BaseNode[State]):
    async def run(self, ctx) -> Feedback:
        result = await email_agent.run(prompt, message_history=ctx.state.messages)
        ctx.state.messages += result.new_messages()
        return Feedback(result.output)

@dataclass
class Feedback(BaseNode[State, None, Email]):
    email: Email
    async def run(self, ctx) -> WriteEmail | End[Email]:
        result = await review_agent.run(format_as_xml(ctx.state.user))
        if result.output.needs_rewrite:
            return WriteEmail(feedback=result.output.feedback)
        return End(self.email)
```

## Mermaid diagrams

```python
print(graph.render())
# → Mermaid stateDiagram-v2 showing all nodes and edges
```

## Dependency injection

```python
@dataclass
class GraphDeps:
    executor: ProcessPoolExecutor

g = GraphBuilder(deps_type=GraphDeps)
# Nodes use: ctx.deps.executor
deps = GraphDeps(ProcessPoolExecutor())
await graph.run(inputs=4, deps=deps)
```
