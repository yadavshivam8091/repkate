# BE Spec — conversation_service/tools subsystem (ports + domain-split + registry)

**Owner:** Codex (BE), THIS repo only. Do NOT touch the frontend, the `workflow_orchestration_service` LangGraph (deploy/run) + its `AuthClaims`/`context.py`, the streaming transport, or the durable seq log. Do NOT commit (leave unstaged; known git ref-lock + pre-existing WIP). Keep **ruff + mypy clean** on changed files; add tests; keep the existing suite green. Append a per-item note to `agent-memory/AGENT_CONVERSATION.md`.

## Goal
Refactor the chat agent's **tools** into a clean, domain-split, ports-&-adapters subsystem with a declarative **registry**, **reusing the existing handler logic** in `tools/handlers.py` (no behavior change). This is the tool layer for the upcoming Pydantic AI chat engine (`#3`), so tools must stay **framework-agnostic** — only the registry's `register_tools(agent)` may import `pydantic_ai`, behind a guarded import. One tool module per domain (workflow, run, interaction).

Design patterns to apply (the user explicitly asked for high-class code): **Ports & Adapters (hexagonal)** via typed `Protocol`s, **Registry** (declarative `ToolSpec`), **Command/handler** dispatch, **domain Strategy classes**. Framework isolation: `pydantic_ai` confined to `registry.register_tools`.

## Current state (read these first)
- `tools/handlers.py` — flat functions `(deps: TurnDeps, slots: dict) -> TurnResult` + `HANDLERS: dict[(object,action)] -> fn`. Keys: `("workflow","show")`, `("run","show")`, `("workflow","run")`, `("workflow","pause")`, `("workflow","activate")`, `("workflow","create")`, `(None,"submit_input")`. Logic uses `deps.clients.{workflows,runs,invocations}` (PlatformClient) and `deps.services.{composer,interactions}` (currently `object`/`getattr` duck-typed — replace with typed ports).
- `tools/turn_deps.py` — `TurnDeps{auth, services, turn, clients}` + `from_turn_context()` (KEEP). The LangGraph `turn_deps(runtime: ToolRuntime)` + `build_tool_config()` are LangGraph-only — they're superseded by the registry; remove them (and `tools/langchain_tools.py`) once registry replaces them, after confirming no other importers.
- `ports.py` — `Services`, `TurnContext{auth, session, message_text, services, …}`, `TurnResult{assistant_parts, session_state, pending_action_json, suggestions, …, .assistant_text}`, `TurnSuggestion`, `ConversationEnginePort`.
- `engine_helpers` (`helpers.*`) and `schemas` (`TextPart`, `SuggestionsPart`, `WorkflowConfigPart`, `WorkflowPickerPart`, `ErrorPart`, `PendingActionType`, …) — reuse as-is.

## Target structure
```
tools/
  ports.py            ← NEW: typed Protocols (the ports the tools depend on)
  registry.py         ← NEW: ToolSpec + TOOL_SPECS + dispatch() + register_tools(agent)
  args.py             ← NEW: Pydantic arg models (the LLM-visible tool schemas)
  handlers/
    __init__.py       ← assembles HANDLERS from the domain classes (stable keys)
    workflow.py       ← class WorkflowTools (show / run / pause / activate / create)
    run.py            ← class RunTools (show)
    interaction.py    ← class InteractionTools (submit_input)
  turn_deps.py        ← keep TurnDeps + from_turn_context; drop LangGraph ToolRuntime fns
  (delete) handlers.py, langchain_tools.py   ← logic moves into handlers/<domain>.py
```

## 1. Ports (`tools/ports.py`) — replace duck-typing with Protocols
Define `@runtime_checkable Protocol`s typed against the REAL signatures/returns (read the source modules to get exact types — `Page[...]`, `WorkflowOut`, composer result, etc.). At minimum:
- `WorkflowsClient`: `list_workflows(*, limit: int) -> Page[WorkflowListItem]`; `update_workflow(workflow_id: str, req: UpdateWorkflowRequest) -> WorkflowOut`.
- `RunsClient`: `list_runs(*, active_only: bool, limit: int) -> Page[RunListItem]`.
- `InvocationsClient`: `invoke(create: WorkflowInvocationCreate) -> Invocation` (with `.run`).
- `ComposerPort`: `evaluate_for_account(account_id: str, req: ComposerEvaluateRequest) -> ComposerResult`.
- `InteractionsPort`: `submit(interaction_id: str, value: dict[str, Any]) -> None`.
Type `TurnDeps.clients` / the relevant `Services` fields against these ports (no more `object` + `getattr`). Keep optional-port handling explicit (a port may be absent → typed `| None` + a clean guard, not bare `getattr`).

## 2. Domain handler classes (`tools/handlers/<domain>.py`)
Move the existing logic VERBATIM into cohesive classes — **no behavior change**, just organized + typed against the ports:
- `WorkflowTools(deps: TurnDeps)` → `async def show()`, `run(slots)`, `pause()`, `activate()`, `create(slots)` (the `_set_workflow_status` helper becomes a private method).
- `RunTools(deps)` → `async def show(slots)` (current `list_runs`).
- `InteractionTools(deps)` → `async def submit_input(slots)`.
- `handlers/__init__.py` exposes `build_handlers()` / a `HANDLERS` map preserving the existing `(object, action)` keys, so dispatch is unchanged.
Keep returning the same `TurnResult` Part structures (TextPart/SuggestionsPart/WorkflowConfigPart/WorkflowPickerPart/ErrorPart).

## 3. Args models (`tools/args.py`)
One Pydantic `BaseModel` per tool that takes args (the LLM-visible schema; `RunContext`/deps never appear here):
- `RunWorkflowArgs{ workflow_id: str | None = None }`
- `CreateWorkflowArgs{ command: str; title_hint: str | None = None }`
- `ListRunsArgs{ active_only: bool = False }`
- `SubmitInputArgs{ interaction_id: str; value: dict[str, Any] = {} }`
- read-only tools (workflow show, pause, activate) take no args.

## 4. Registry (`tools/registry.py`)
- `@dataclass(frozen=True, slots=True) ToolSpec`: `name: str`, `description: str`, `route: tuple[str|None,str]`, `args: type[BaseModel] | None = None`, `requires_approval: bool = False`.
- `TOOL_SPECS: list[ToolSpec]` — declarative surface (the single governance point):
  - `list_workflows` → `("workflow","show")`
  - `list_runs` → `("run","show")`, args `ListRunsArgs`
  - `create_workflow` → `("workflow","create")`, args `CreateWorkflowArgs`
  - `run_workflow` → `("workflow","run")`, args `RunWorkflowArgs`, **requires_approval=True**
  - `pause_workflow` → `("workflow","pause")`, **requires_approval=True**
  - `activate_workflow` → `("workflow","activate")`, **requires_approval=True**
  - `submit_input` → `(None,"submit_input")`, args `SubmitInputArgs`  *(internal; may be excluded from the LLM toolset — flag it)*
- `async def dispatch(route, slots, deps) -> TurnResult` — looks up `HANDLERS[route]`, runs it. Single execution path.
- `def register_tools(agent) -> None` — **the only place that imports `pydantic_ai`** (guarded: `try: from pydantic_ai import Agent, RunContext except ImportError: ...`). For each `ToolSpec`, register an `@agent.tool` whose function takes `ctx: RunContext[TurnDeps]` (+ the typed args model fields), builds `slots` from the args, calls `await dispatch(spec.route, slots, ctx.deps)`, and returns `result.assistant_text` (richer Part handling stays in the engine bridge, next task). Pass `requires_approval=spec.requires_approval`.

## 5. Constraints / quality bar
- **Framework isolation:** nothing under `tools/handlers/` or `tools/ports.py`/`args.py` imports `pydantic_ai`. Only `registry.register_tools` does (guarded).
- **No new `Any`/`getattr` duck-typing** for services — use the typed ports.
- **No behavior regression** — same `TurnResult`s for the same inputs; keep the `(object, action)` keys stable.
- ruff + mypy clean on all changed/new files; add unit tests per domain (workflow show/run/pause/activate/create, run show, interaction submit) + a registry dispatch test + a `register_tools` smoke test (skipped if `pydantic_ai` not installed).
- Do NOT build the engine adapter or wire `module.py` here — that's the next task. Just leave `register_tools(agent)` ready.

## Acceptance
ruff + mypy clean; new + existing tests green; `tools/handlers/` is domain-split and framework-agnostic; `registry.py` is the single declarative tool surface with approval gating; behavior unchanged.
