# Information agent

Answers questions about the person's workflows and what can be built. It is
read-only and never changes anything.

- **In:** `InformationInput`: the question, and what the caller already understood of it (`intent`).
- **Out:** live events, then `InformationOutput` last: the answer (`reply`).
- **Ports:** `InformationPorts`: `workflow`, `capability`, `execution` (runs). Without `execution` it says runs can't be read here.

```python
agent = Information(InformationAgent(provider))
async for item in agent.run(InformationInput(request="how many workflows do I have?"), InformationPorts(...)):
    ...  # the last item is the InformationOutput
```

- Chat adapter: `chat_engine/adapters/information.py`.
