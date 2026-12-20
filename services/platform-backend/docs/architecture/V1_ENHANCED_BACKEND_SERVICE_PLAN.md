# V1 Enhanced Backend Service Plan

## Summary

Repkate V1 backend stays as one FastAPI deployable, but internally it should be structured like independent services. Each module owns its own data and exposes ports/interfaces so the module can later move behind HTTP, gRPC, or events without rewriting business logic.

Core rule:

```text
In-process module today.
HTTP/gRPC/event service tomorrow.
Same port contract.
```

For service-by-service user journeys and trigger ownership, read:

```text
SERVICE_WISE_USER_SCENARIOS_V1.md
```

The current database has not been set up for production. Use final service, module, API, table, and identifier names now instead of carrying legacy development names forward.

## Final Backend Service Modules

```text
user_service
conversation_service
composer_service
external_integration_service
workflow_metadata_service
workflow_invocation_service
workflow_provisioning_service
workflow_runtime_monitoring_service
scheduler_service
workflow_output_service
notification_service
```

## Current To Target Mapping

| Current module | Target module | Action |
|---|---|---|
| `auth` | `user_service` | Rename |
| `connect` | `external_integration_service/guided_login` | Merge |
| `credentials` | `external_integration_service/credential_vault` | Merge |
| `workflows` | `workflow_metadata_service` | Rename and expand |
| `portal_packs` | `workflow_metadata_service/capability_registry` | Merge |
| `runs` | `workflow_provisioning_service` | Rename |
| `control_plane` | `workflow_runtime_monitoring_service` | Rename |
| `scheduler` | `scheduler_service` | Keep service name explicit |
| `storage` | `workflow_output_service` | Rename |
| `notifications` | `notification_service` | Rename lightly |
| new | `conversation_service` | Add |
| new | `composer_service` | Add |
| new | `workflow_invocation_service` | Add |

## Service Responsibilities

| Service | Owns | Does not own |
|---|---|---|
| `user_service` | Users, accounts, login, OAuth login, OTP, profile, subscription | External integrations, workflow execution |
| `conversation_service` | Web chat, WhatsApp replies, voice transcripts, prompts, approvals, resume tokens | Workflow JSON generation, runtime execution |
| `composer_service` | Turns user command into workflow draft or typed missing-requirement outcome | Integration storage, run creation, runtime |
| `external_integration_service` | Gmail, Outlook, SMTP, Slack, WhatsApp, MCP, website/portal login profiles, encrypted refs | Workflow metadata, runtime jobs |
| `workflow_metadata_service` | Workflow definitions, versions, templates, portal packs, capability manifests, workflow schema/compiler | Run provisioning, runtime monitoring |
| `workflow_invocation_service` | Trigger intake from scheduler, WhatsApp, web, voice, API, webhook | Integration setup, runtime health |
| `workflow_provisioning_service` | Workflow installations, prepared workflow state, concrete workflow run/step/action rows when invocation requests a run | Trigger intake, runtime container monitoring |
| `workflow_runtime_monitoring_service` | Runtime status, heartbeats, runtime events, deadletters, restart/provisioning adapters | User command intake |
| `scheduler_service` | Schedule definitions and due-trigger detection | Workflow run creation directly |
| `workflow_output_service` | Run files, conversation files, file metadata, durable mounted paths, checksums, download access | Workflow state decisions |
| `notification_service` | Low-level delivery of platform messages | Conversation state, user-owned integrations |

## Target Folder Shape

```text
src/repkate_backend/modules/
  _shared/
    ports/
    events/
    contracts/
    module_registry.py
    errors.py

  user_service/
  conversation_service/
  composer_service/

  external_integration_service/
    providers/
    guided_login/
    credential_vault/

  workflow_metadata_service/
    workflow_definitions/
    workflow_versions/
    workflow_templates/
    capability_registry/
    portal_packs/
    workflow_kernel/

  workflow_invocation_service/
  workflow_provisioning_service/
  workflow_runtime_monitoring_service/
  scheduler_service/
  workflow_output_service/
  notification_service/
```

## External Integration Service

`external_integration_service` is the product-facing boundary for systems connected by an account.

It owns:

```text
google_gmail
microsoft_outlook
smtp
slack
whatsapp
mcp_server
api_key_connection
website_login_profile
gst_portal_profile
bank_portal_profile
```

Internal split:

```text
external_integration_service/
  providers/
  guided_login/
  credential_vault/
```

Rules:

- Other services use `integration_ref`, `credential_ref`, and `profile_ref`.
- Raw secrets stay inside `credential_vault`.
- Composer never sees raw credentials.
- Portal or website login sessions are guided login sessions under this service, not a separate top-level `connect` module.

## Conversation Service

`conversation_service` owns channel conversations and presentation of user input/output.
`user_interaction_service` owns durable pending actions and their responses.

It handles:

```text
web chat
WhatsApp replies
voice transcripts
composer clarification prompts
missing integration prompts
runtime approval requests
OTP requests
manual takeover prompts
resume tokens
pending actions
```

Composer-time flow:

```text
conversation_service -> composer_service
composer_service -> external_integration_service
composer_service -> workflow_metadata_service
conversation_service sends prompt/action to user
```

Runtime-time flow:

```text
runtime emits USER_INPUT_REQUIRED
workflow_runtime_monitoring_service receives event
user_interaction_service creates durable pending action
conversation_service presents it through web/WhatsApp/etc.
user replies/approves
conversation_service emits USER_INPUT_RECEIVED
runtime resumes from checkpoint
```

## Workflow Metadata Service

`workflow_metadata_service` is metadata-only. It owns:

```text
workflow_definition
workflow_version
workflow_installation
workflow_template
workflow_package
portal_pack_version
capability_manifest
workflow_json_schema
compiled_workflow_metadata
```

It includes the workflow kernel:

```text
workflow_kernel/
  contracts/
  compiler.py
  errors.py
```

Compiler responsibility:

```text
validate workflow JSON
resolve capability manifests
attach policy
produce immutable compiled metadata/run plan
```

It does not enqueue jobs or execute workflows.

## Workflow Invocation Service

`workflow_invocation_service` is the trigger intake service.

Inputs:

```text
scheduler due event
WhatsApp command
web direct command
voice command
manual API trigger
external webhook later
```

Responsibilities:

```text
normalize trigger payload
dedupe by source/idempotency key
resolve target workflow installation
route raw command to conversation/composer when needed
call WorkflowProvisioningPort
```

Events:

```text
WORKFLOW_INVOCATION_ACCEPTED
WORKFLOW_INVOCATION_REJECTED
WORKFLOW_PROVISION_REQUESTED
```

## Workflow Provisioning Service

`workflow_provisioning_service` creates workflow installations and concrete
workflow run records after requirements are complete and invocation asks for a
run.

It owns:

```text
workflow_installation readiness/provisioned config
workflow_run
workflow_run_step
workflow_run_action
workflow_run_event
run_idempotency_key
runtime_job_request
```

Flow:

```text
1. Receive install/prepared-workflow request after composer requirements are complete.
2. Create or update workflow_installation for the account.
3. Receive run creation request from workflow_invocation_service.
4. Load pinned workflow metadata.
5. Create workflow_run, workflow_run_step, and workflow_run_action rows.
6. Build runtime job payload.
7. Return runtime job request to invocation/runtime routing flow.
```

## Workflow Runtime Monitoring Service

`workflow_runtime_monitoring_service` monitors and manages account runtime infrastructure.

It owns:

```text
account_runtime
runtime_heartbeat
runtime_event
runtime_route_attempt
runtime_health_snapshot
deadletter_job
```

Responsibilities:

```text
monitor runtime heartbeats
consume runtime events
reduce runtime state
detect unhealthy/stuck runtimes
restart/wake/provision runtime
track deadletters
expose admin runtime visibility
```

## Workflow Output Service

`workflow_output_service` manages durable workflow and conversation files.

V1 storage assumption:

```text
runtime containers write to mounted durable storage such as NFS/shared volume
Postgres metadata is source of truth for ownership/lifecycle
object storage sync can come later
```

Two file categories:

```text
A. Run files
B. Conversation files
```

Run files:

```text
GST report PDF
bank statement CSV
browser screenshot
Playwright trace
runtime log bundle
extracted JSON
debug bundle
```

Conversation files:

```text
user-uploaded PDF
user-uploaded Excel
voice transcript attachment
composer-generated preview file
approval attachment
chat-export/debug file
```

Suggested mounted layout:

```text
/mnt/repkate/accounts/{account_id}/
  runs/{run_id}/
    downloads/
    outputs/
    screenshots/
    logs/
    traces/
    debug/
  conversations/{conversation_id}/
    uploads/
    generated/
    attachments/
  profiles/
    browser/
```

## Identifier Strategy

Use compact typed prefixes, explicit relation columns, and time-sortable suffixes. Do not embed full parent hierarchy into primary IDs.

Primary IDs should stay short enough for logs, URLs, and DB indexes.

### ID format

Use:

```text
<prefix>_<time-sortable-id>
```

Preferred suffix:

```text
ULID or UUIDv7
```

Examples:

```text
acct_01JZ8Z9ZQ4N6P7E8R9T0Y1U2I3
wf_01JZ8ZA6H9P2Q3R4S5T6U7V8W9
run_01JZ8ZAD7K8L9M0N1P2Q3R4S5T
rt_20260616_034812_a7f2
```

### Runtime ID rule

Runtime IDs can be more time-based and compact because they are operational objects.

Recommended runtime format:

```text
rt_<yyyymmdd>_<hhmmss>_<short-random>
```

Example:

```text
rt_20260616_034812_a7f2
```

Still store relationships separately:

```text
account_runtime.account_id
account_runtime.active_workflow_run_id
account_runtime.runtime_provider
account_runtime.container_id
```

Do not encode `account_id + workflow_id + run_id` inside `runtime_id`.

### Prefixes

Use short prefixes only:

```text
acct account
usr  user
wf   workflow definition
wfv  workflow version
wfi  workflow installation
inv  workflow invocation
run  workflow run
step workflow run step
act  workflow run action
rt   runtime
evt  event
file workflow file
conv conversation
msg  message
ext  external integration
cred credential ref
prof browser profile ref
```

Avoid long prefixes such as:

```text
runtime_event
workflow_invocation
notification_delivery_attempt
```

### Relationship columns

Relationships must be modeled with explicit foreign key columns, not parsed from IDs.

Examples:

```text
workflow_definition.id = wf_...
workflow_definition.account_id = acct_...

workflow_version.id = wfv_...
workflow_version.workflow_definition_id = wf_...
workflow_version.account_id = acct_...

workflow_run.id = run_...
workflow_run.account_id = acct_...
workflow_run.workflow_definition_id = wf_...
workflow_run.workflow_version_id = wfv_...
workflow_run.workflow_invocation_id = inv_...

account_runtime.id = rt_20260616_034812_a7f2
account_runtime.account_id = acct_...
account_runtime.active_workflow_run_id = run_...

runtime_event.id = evt_...
runtime_event.account_id = acct_...
runtime_event.runtime_id = rt_...
runtime_event.workflow_run_id = run_...

workflow_file.id = file_...
workflow_file.account_id = acct_...
workflow_file.workflow_run_id nullable
workflow_file.conversation_id nullable
```

### DB column size

Use:

```text
String(80)
```

for ID columns in the clean DB baseline.

Actual IDs should normally be much shorter:

- ULID style: around 30-36 chars with prefix.
- Runtime time style: around 22 chars.

### Logging rule

Always log relation IDs as separate structured fields:

```json
{
  "account_id": "acct_...",
  "workflow_id": "wf_...",
  "run_id": "run_...",
  "runtime_id": "rt_20260616_034812_a7f2"
}
```

Do not use one packed mega-id.

## Ports

Required ports:

```text
UserContextPort
ConversationPort
ComposerPort
ExternalIntegrationPort
WorkflowMetadataPort
WorkflowInvocationPort
WorkflowProvisioningPort
WorkflowRuntimeMonitoringPort
SchedulerPort
WorkflowOutputPort
NotificationPort
```

Allowed examples:

```text
composer_service -> ExternalIntegrationPort
composer_service -> WorkflowMetadataPort
conversation_service -> ComposerPort
conversation_service -> NotificationPort
workflow_invocation_service -> WorkflowProvisioningPort
workflow_provisioning_service -> WorkflowMetadataPort
workflow_provisioning_service -> ExternalIntegrationPort
workflow_runtime_monitoring_service -> WorkflowOutputPort
scheduler_service -> WorkflowInvocationPort
```

Disallowed:

```text
composer_service imports external_integration_service.repository
workflow_invocation_service imports workflow_provisioning_service.repository
workflow_runtime_monitoring_service imports workflow_provisioning_service.models
```

## Main End-To-End Flow

```text
Web / WhatsApp / Voice / API
  -> conversation_service
  -> composer_service
  -> external_integration_service
  -> workflow_metadata_service
  -> user accepts workflow
  -> workflow_invocation_service
  -> workflow_provisioning_service
  -> QueuePort / Valkey Streams
  -> Account Runtime
  -> workflow_runtime_monitoring_service
  -> workflow_output_service
  -> external_integration_service or notification_service
```

## Existing Workflow Trigger Flow

```text
scheduler_service / WhatsApp / voice / direct API
  -> workflow_invocation_service
  -> dedupe + normalize trigger
  -> workflow_provisioning_service
  -> create workflow_run
  -> create runtime job request
  -> publish RUN_REQUESTED through QueuePort
  -> runtime executes
  -> workflow_output_service registers outputs
  -> notification_service or external_integration_service sends result
```

## Runtime User Input Flow

```text
1. Runtime emits USER_INPUT_REQUIRED.
2. workflow_runtime_monitoring_service receives runtime event.
3. workflow_provisioning_service marks run WAITING_FOR_USER.
4. user_interaction_service creates pending runtime action.
5. conversation_service sends the durable action through web/WhatsApp/etc.
6. User replies or approves.
7. user_interaction_service records the response.
8. conversation_service validates channel/session context and emits USER_INPUT_RECEIVED.
9. workflow_runtime_monitoring_service sends RUN_RESUME to runtime queue.
10. Runtime continues from checkpoint.
```

## Clean Development Database Baseline

Because the database is not initialized for production, create a clean baseline from final names.

Migration direction:

- Replace development migration chain with one clean `alembic/versions/0001_initial_schema.py`.
- Use final table names from the start.
- Use final enum names from the start.
- Use `String(80)` for identifier columns.
- Add indexes for `account_id`, `workflow_id`, `run_id`, `conversation_id`, `status`, and `created_at` where relevant.
- Do not create compatibility rename migrations.

Final table groups:

```text
User Service:
account
user
membership
oauth_account
refresh_token
otp_code
subscription

Conversation Service:
conversation_session
conversation_message
conversation_resume_token

User Interaction Service:
user_interaction

Composer Service:
compose_session
compose_attempt
compose_draft
compose_validation_report

External Integration Service:
external_integration
external_integration_account
external_integration_token
guided_login_session
credential_ref
browser_profile_ref

Workflow Metadata Service:
workflow_definition
workflow_version
workflow_installation
workflow_template
workflow_template_version
workflow_package
capability_manifest
portal_pack_version
compiled_workflow_metadata

Workflow Invocation Service:
workflow_invocation
workflow_invocation_event
workflow_invocation_dedup_key

Workflow Provisioning Service:
workflow_run
workflow_run_step
workflow_run_action
workflow_run_event
runtime_job_request

Workflow Runtime Monitoring Service:
account_runtime
runtime_heartbeat
runtime_event
runtime_route_attempt
runtime_health_snapshot
deadletter_job

Scheduler Service:
workflow_schedule
schedule_due_event

Workflow Output Service:
workflow_file
workflow_file_version
workflow_file_access_grant
workflow_file_sync_state

Notification Service:
notification
notification_delivery_attempt
notification_template
```

## API Direction

Frontend/API consumers are still early, so public APIs can move to final names now.

Use:

```text
/api/v1/users
/api/v1/auth
/api/v1/conversations
/api/v1/external-integrations
/api/v1/workflows
/api/v1/workflows/compose
/api/v1/workflow-invocations
/api/v1/workflow-runs
/api/v1/runtime-monitoring
/api/v1/scheduler
/api/v1/workflow-outputs
/api/v1/notifications
/api/v1/capabilities
```

Keep `/api/v1/auth` because authentication remains a clear user-facing API even though the owning module is `user_service`.

## Backend Coding Standards

- Services own business logic; routers stay thin.
- Repositories only perform persistence operations.
- Cross-module calls go through ports/interfaces or events.
- Do not directly import another module's repository or ORM model.
- Every service module should use the project logger pattern consistently.
- Prefer structured logging with stable fields such as `account_id`, `user_id`, `workflow_id`, `run_id`, `conversation_id`, `trace_id`, and `request_id`.
- Never log raw secrets, tokens, OTPs, page HTML, browser profile data, file contents, or secret-bearing credential values.
- Log state transitions and external calls at info level.
- Log retries, recoverable failures, and user-wait states at warning level.
- Log unexpected exceptions with structured exception fields.
- Use typed exceptions and stable error codes for expected domain failures.

## Module Comment Standard

Every module `__init__.py` should include:

```python
"""<Service Name> module.

Owns:
- ...

Does not own:
- ...

Future extraction:
- can become `<future-service-name>`

Cross-module contract:
- exports <PortName>
- other modules must not import repository/models directly
"""
```

## Implementation Phases

1. Add this architecture doc and link it from the architecture README.
2. Add ownership comments to existing module `__init__.py` files.
3. Add `_shared/ports` and module registry.
4. Create `external_integration_service` and move `connect`/`credentials` behind final names.
5. Create `workflow_metadata_service` and move workflows/templates/portal packs/kernel concepts.
6. Add `conversation_service` and `composer_service`.
7. Add `workflow_invocation_service`.
8. Rename internal run ownership to `workflow_provisioning_service`.
9. Rename internal control plane ownership to `workflow_runtime_monitoring_service`.
10. Rename internal storage ownership to `workflow_output_service` with run-file and conversation-file support.
11. Replace old development migrations with the clean `0001_initial_schema.py`.

## Acceptance Criteria

- Final service names are clear and product-aligned.
- Existing development-only names are replaced before DB setup.
- Future microservice extraction only replaces port implementations.
- `conversation_service` owns composer-time and runtime-time user input/output.
- `workflow_output_service` supports run files and conversation files over NFS/shared storage.
- `external_integration_service` replaces separate top-level `connect` and `credentials`.
- Runtime monitoring is separate from workflow provisioning.
- IDs use compact prefixes.
- Runtime IDs use compact time-based format.
- Relationships stay in explicit columns.
- DB baseline uses `String(80)` for ID fields.
- Logs include IDs as structured fields.
