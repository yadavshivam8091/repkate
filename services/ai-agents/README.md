# repkate-ai-agents

The agent runner. **An agent run is a Temporal workflow, implemented here, on task
queue `agent`.**

The Java engine is the single front door. Every run starts as a `RunWorkflow` there;
when the plan's `kind` is `agent_workflow` it starts `AgentRunWorkflow` as a CHILD on
this queue and awaits it. A pass-through parent hands its own `runId` down and does
not mint a second run row.

```
loop:
  turn = agent_turn(defn, history, results)     # the model call, in an activity
  if turn is the answer:  it was validated against output_schema — return it
  for call in turn.approvals:  create_interaction; await the signal; then run it
  for call in turn.calls:      check the ref is granted; execute_capability
  ceilings every pass: max_steps, max_spend, deadline
```

`POST /v1/execute` is the same contract the connector service speaks, so the engine's
one `ExecutorPort` reaches both and differs only by base URL. It starts the same
workflow: a single agent step is a run nobody wrote a plan for.

## The one rule

`workflow.py` holds the loop, the awaits and the dispatch, and **nothing else**.
Model calls, agent construction, validation and all I/O live in activities, and
activities are named by string so that importing one cannot pull Pydantic AI into the
sandbox. The Python SDK's sandbox is documented as "not foolproof", so this is a rule
about the file, not a hope about the sandbox. `tests/test_workflow.py` enforces it.

## Layout

| file | |
|---|---|
| `compile.py` | `build()` + `turn()` — definition in, agent out. The whole product. |
| `workflow.py` | `AgentRunWorkflow`. Loop, awaits, dispatch. |
| `activities.py` | `agent_turn`, `execute_capability`, `create_interaction`. |
| `validate.py` | jsonschema in and out. |
| `quota.py` | spend ceiling (pure, applied in the loop) + per-account concurrency. |
| `registry.py` | `definitions/*.json`, served as `GET /v1/catalog`. |
| `main.py` · `worker.py` | the HTTP door and the worker on queue `agent`. |

There is no per-agent Python. A prebuilt agent and one a customer built this morning
are the same code path — both are a definition.

## Gaps, deliberately left open

1. **The spend cap is a placeholder.** The mechanism is real: the cap is enforced on
   every pass and a run that hits it fails non-retryably with type
   `agent.spend_cap_exceeded`. The *number* (`AGENT_MAX_SPEND_USD`, currently 1.00)
   and what a user is shown when a run stops there are product decisions nobody has
   made. Both live in `config.py` and one line of `workflow.py`.
2. **One prebuilt agent has real instructions**: `agent.gst.reconcile`. The other 44
   rows in the backend's `catalog/agents/` have schemas and no prompt. They will not
   run until somebody writes them.
3. **`account_id` does not reach a plan-started run.** The Java `RunCommand` has no
   account, so the per-account concurrency ceiling only bites on the `/v1/execute`
   path. Adding it to `RunCommand` is the fix.
4. **Nothing signals an approval yet.** `create_interaction` posts the same body to
   the same backend endpoint as the Java engine's human gate, but the answer has to
   come back as an `approved` signal on the CHILD workflow, whose id is the parent's
   plus `:agent`. The backend currently only knows how to signal `gateAnswered` on
   the parent. That plumbing does not exist on either side.
5. **Cost is priced by `genai-prices` from the model id.** A model it does not know
   reports zero, and the cap never fires. Keep `MODEL_ALLOWLIST` to models it prices.
