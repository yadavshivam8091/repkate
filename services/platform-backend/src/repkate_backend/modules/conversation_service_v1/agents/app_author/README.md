# App author

Plans an app from what the person asks for, then builds its parts one at a
time and attaches each to the app. With `confirm_next_part` on, it asks before
building each next part.

- **In:** `AppAuthorInput`: the request, the app and its parts, the plan so far, and any card or question left waiting with its answer.
- **Out:** live events, then `AppAuthorOutput` last: the reply, a card or a question, the plan after this run, and what it saved or attached.
- **Ports:** `AppAuthorPorts`: `apps`, `workflow`, `catalog`, `pieces` (builds one part), `templates`.
- **State:** none kept. What must outlive a run (`plan`, `waiting`) comes back in the output; hand it back in the next input.

```python
author = AppAuthor(AppAuthoringAgent(provider))
async for item in author.run(AppAuthorInput(request="a complaints desk"), AppAuthorPorts(apps=apps, pieces=pieces)):
    ...  # the last item is the AppAuthorOutput
```

- `plan.py`: the build's to-do. `build.py`: building the next part. `agent.py`: its tools.
- Chat adapter: `chat_engine/adapters/app_author.py`; parts are built through `adapters/pieces.py`.
