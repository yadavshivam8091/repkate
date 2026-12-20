# Kind classifier

Says whether a request is for a step-by-step workflow or an assistant (a
workflow that needs judgement while it runs). It takes three votes per
decision, and a tie goes to `workflow`, the kind a person can inspect and correct.

- **In:** the request's text. **Out:** `"workflow"` or `"agent_workflow"`. It never raises.

```python
kind = await KindClassifier(provider).classify("sort my support emails by urgency")
```

- Chat adapter: `chat_engine/adapters/kind.py`.
