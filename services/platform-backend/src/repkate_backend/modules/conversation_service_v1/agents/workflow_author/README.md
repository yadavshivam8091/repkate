# Workflow author

Builds and edits step-by-step workflows. It proposes changes as a card, and saves only once the card is approved.

- **In:** `AuthorInput`: the request and the document as it stands; after a card is answered, the paused call (`waiting`) and the `answer`.
- **Out:** live events, then `AuthorOutput` last: the reply, a card (`card_call`, `card_preview`), a question, or what it saved.
- **Ports:** `AuthorPorts`: `capability` (search the catalog), `workflow` (documents and templates), `catalog` (validate).
- **State:** none kept. A card left waiting comes back as `waiting` in the next input.

```python
author = DocumentAuthor(WorkflowAuthoringAgent(provider))
async for item in author.run(AuthorInput(request="email me new leads every morning"), AuthorPorts(...)):
    ...  # the last item is the AuthorOutput
output = await author.propose(AuthorInput(request="email me new leads every morning"), AuthorPorts(...))  # one quiet run
```

- Runs on the harness it shares with the other document author: `agents/authoring/`.
- Chat adapter: `chat_engine/adapters/workflow_author.py` (it serves both document authors).
