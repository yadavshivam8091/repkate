# Agents

Each agent is a folder with its own input, output and ports. It runs on its own,
with no chat, session or chat state: whoever runs it (the chat, a script, a
test) hands it everything it needs, and keeps whatever it hands back.

| Folder | Does | In → out |
|---|---|---|
| `intent/` | Says what kind of request a message is | `IntentInput` → `IntentOutput` |
| `kind/` | Says whether a request is a workflow or an assistant | text → `"workflow"` or `"agent_workflow"` |
| `information/` | Answers questions about workflows and capabilities (read-only) | `InformationInput` → `InformationOutput` |
| `workflow_author/` | Builds and edits step-by-step workflows | `AuthorInput` → `AuthorOutput` |
| `agent_author/` | Builds and edits assistants | `AuthorInput` → `AuthorOutput` |
| `app_author/` | Plans an app and builds its parts one by one | `AppAuthorInput` → `AppAuthorOutput` |

Every agent is built with a model provider (any `LlmModelPort`; tests use
`tests.fakes.FakeModelProvider`) and, optionally, its `Limits`. `module.py` builds
them from settings: `conversation_agents` sets one agent's model, fallback,
timeout and caps; `conversation_fallback_llm` is every agent's fallback.

The kit they share:

- `events.py`: what a run streams (progress, cards, panels, text).
- `leg.py`: runs one agent and streams its events.
- `contract.py`: the shape every agent has (`TargetAgent`), and `CardAnswer`.
- `authoring/`: the harness both document authors run on.
- `toolbox/`: tools over the ports. `ports/`: what the tools call out through.
- `limits.py`, `compaction.py`: a run's caps, and history kept short.
- `kit.py`: what every agent is built with (compaction, the tool policy, a trace
  span per run with its name, versions, turn, tokens and cost).
- `registry.py`: every agent, by the name the chat routes to.

## Rules

Checked by `tests/architecture/test_import_contracts.py` (pyproject, `conversation-*`):

- An agent imports nothing of the chat, and no settings.
- Agents never import each other, and the kit never imports an agent.
- The chat reaches an agent only through its adapter in `chat_engine/adapters/`.
- A tool writes only after the person approves its card. Every tool is listed in
  `toolbox/policy.py` as CARD, INSTANT (writes at once, with the reason) or READ,
  and its ports refuse any write the tool may not make.
- A card applies once: when its save has happened, a failed turn does not leave
  it waiting, so Retry cannot save a second copy.

Each contract's JSON Schema is pinned in `tests/architecture/agent_contracts.golden.json`.

## Adding an agent

1. A folder here: `agent.py` (built with `kit.capabilities(...)`), `prompt.md`,
   `contract.py` (input, output, `VERSION`), `deps.py`, `run.py` (its ports `guarded`).
   New tools go in `toolbox/policy.py`.
2. Its name in `registry.py`, and in the agents layer of `conversation-agents-independent` in `pyproject.toml`.
3. An adapter in `chat_engine/adapters/`: the chat's turn to its input, and its output back.
4. A test that runs it alone (like `tests/unit/test_agents_run_alone.py`); then refresh the contracts snapshot.
