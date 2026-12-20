# Chat Workflow Production Runbook

This document is the release checklist for the chat-to-workflow authoring flow.
It covers chat messages, structured workflow edits, approval cards, compose/deploy
orchestration, and their replayable progress events.

## Required Production Configuration

Set these before running more than one backend instance:

```env
PUSH_BACKEND=redis
PUSH_REDIS_URL=redis://<shared-valkey>:6379/0
WORKFLOW_EVENT_BACKEND=redis
WORKFLOW_EVENT_REDIS_URL=redis://<shared-valkey>:6379/0
RUNTIME_API_TOKEN=<long-random-service-token>
```

`PUSH_BACKEND=memory` and `WORKFLOW_EVENT_BACKEND=memory` are single-process
development modes only. They do not deliver live events when the browser and the
orchestration worker land on different application instances.

## Release Checks

1. Run `./.venv/bin/alembic upgrade head`.
2. Run targeted validation:
   `./.venv/bin/pytest -q tests/unit/test_conversation_engine.py tests/unit/test_conversation_text_delta_bargein.py tests/unit/test_conversation_frame_log.py tests/unit/test_conversation_tools.py tests/unit/test_workflow_change_preview.py tests/unit/test_workflow_edit_validation.py tests/unit/test_chat_prompt_contracts.py tests/unit/test_production_workflow_contracts.py tests/unit/test_phase8c_composer_and_deploy.py`.
3. Start at least two backend instances with shared Postgres and Redis/Valkey.
4. Create one workflow, edit it through the chat approval card, install it, then
   reconnect the browser while progress is active. Verify the saved progress card
   replays in the same order.
5. Submit the same approval twice concurrently from two backend instances. Only
   one user message and one downstream orchestration command may be created; the
   other response is `already_processing`.
6. Verify a scheduled workflow cannot publish while required runtime inputs have
   no saved default.
7. Publish a two-step workflow where the second capability maps an output from
   the first. Confirm deployment rejects a missing capability version, a forward
   reference, an unknown output path, or an incompatible source/target type.
8. Run a browser workflow through profile restore, an OTP or takeover gate,
   resume, timeout, and event replay. Confirm the browser runtime journal carries
   the complete audit trail and the backend renders only the typed interaction
   payload, never a browser secret.

## Metrics and Logs

Prometheus metrics:

- `repkate_conversation_turns_total`
- `repkate_conversation_turn_duration_seconds`
- `repkate_conversation_interactions_total`
All labels are low-cardinality. Use structured logs to find a specific account,
session, workflow, interaction, job, or run. Do not add those identifiers as
Prometheus labels.

Alert on a sustained rise in `outcome="rejected"` or interaction
`outcome="already_processing"`. Investigate
orchestration job failures with the corresponding `trace_id` and
`workflow_orchestration_job` record.

## Recovery Rules

- A visible approval card is claimed under a database row lock before it can cause
  a side effect. A repeated click receives `already_processing`.
- Claims expire after five minutes so a worker crash cannot leave a chat card
  permanently stuck. A retry must still use the same interaction id.
- Answer messages and card resolution commit atomically. A failed local
  submission releases its claim without leaving a partial answer; a newer card is
  never cleared by an older submitter.
- Deploy-time validation is the final authority for capability allowlisting,
  pinned capability versions, parameter schemas, and mapping routes. Prompt text
  is guidance, not an authorization boundary.

## Prompt Changes

Prompts live under
`src/repkate_backend/modules/conversation_service/chat_engine/prompts/`.
Every prompt change must add or update a deterministic scenario in
`tests/unit/test_chat_prompt_contracts.py` before it is deployed. Review
examples for greetings, ambiguous edits, missing capability requests, scheduled
workflows with required inputs, cancellation, and approval denial.

Before a prompt or model release, run the same scenarios against the configured
real conversation model with all state-changing tools disabled:

```sh
./.venv/bin/python scripts/evaluate_conversation_prompts.py
```

The harness records the model id, prompt SHA-256, per-scenario decision, and
pass/fail result. It is intentionally account-free and registers no tools, so it
cannot create, edit, publish, or run a workflow. The deterministic suite protects
the written policy; this staging evaluation checks whether the selected model
follows it.

## Incident Boundaries

The backend can safely retry preparation and queue publication, but it cannot
manufacture exactly-once behavior from an external provider that does not support
an idempotency key. Native connector capabilities must declare whether they support
idempotency; the runtime uses that declaration when deciding retry behavior.
