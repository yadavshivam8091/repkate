# Intent agent

Says what kind of request a message is, so the chat can route it. It never
answers the request itself, apart from small talk. No tools and no ports.

- **In:** `IntentInput`: the message, facts about where it was said, a tapped suggestion's data, earlier turns.
- **Out:** live events, then `IntentOutput` last: `intent_type` (`workflow_authoring`, `execution`, `information` or `general_message`), its `fields`, and a `reply` for small talk.
- The schemas it fills in live in `schemas/`.

```python
async for item in Intent(IntentAgent(provider)).run(IntentInput(request="email me new leads")):
    ...  # the last item is the IntentOutput
```

- Chat adapter: `chat_engine/adapters/intent.py`.
