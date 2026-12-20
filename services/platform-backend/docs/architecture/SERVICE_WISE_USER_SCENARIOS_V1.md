# Service-Wise User Scenarios V1

## Purpose

This file defines the technical product flows service by service. Use this before
writing backend code so module ownership stays clear.

Core rule:

```text
Composer prepares a valid workflow.
Provisioning installs or prepares workflow state after requirements are complete.
Invocation triggers a run.
Runtime monitoring routes and observes execution.
```

## Service Ownership Rules

| Service | Owns | Must not own |
|---|---|---|
| `user_service` | login, register, account, membership, subscription, user profile | workflow composition, runtime execution |
| `conversation_service` | user messages, assistant replies, clarification prompts, approvals, channel session state | workflow JSON generation, credential storage |
| `composer_service` | intent understanding, template customization, missing requirement detection, final `WorkflowJson` creation | raw secret storage, run creation, runtime routing |
| `external_integration_service` | OAuth, API/MCP connections, website login profiles, credential refs, profile refs, guided login sessions | workflow metadata, run lifecycle |
| `workflow_metadata_service` | templates/playbooks, workflow versions, capability manifests, workflow schema, workflow compiler | trigger intake, runtime monitoring |
| `workflow_provisioning_service` | workflow installation/prepared workflow state, concrete run records only after invocation asks for a run | trigger intake, user chat, requirement gathering |
| `workflow_invocation_service` | run trigger intake from UI, scheduler, WhatsApp, voice, API, webhook, admin retry | integration setup, runtime heartbeats |
| `workflow_runtime_monitoring_service` | runtime state, heartbeats, runtime events, route attempts, dead letters, runtime ensure/start through provisioner port | command intake, workflow composition |
| `scheduler_service` | schedules and due trigger detection | direct run creation |
| `workflow_output_service` | run files, conversation files, artifact metadata, mounted durable file paths | workflow decisions |
| `notification_service` | platform-owned outbound delivery | user-owned integration business actions |

Important naming decision:

```text
There is no separate top-level workflow_provisioning_service module in V1.
Runtime ensure/start/stop behavior is exposed as a provisioner port inside
workflow_runtime_monitoring_service.
```

## Shared Concepts

### Template

A product-defined workflow/playbook offered to the user.

Examples:

```text
GST report download
Bank statement download
GST report download and send to email
```

### WorkflowJson

The validated business-level workflow contract created by `composer_service` and
validated/compiled by `workflow_metadata_service`.

It must not contain low-level browser details such as:

```text
selector
xpath
click
wait_for_selector
javascript
script
```

### RunPlan

The immutable internal execution plan compiled from `WorkflowJson`. Runtime
executes `RunPlanAction` records, not raw user text.

### Missing Requirement

Anything needed before workflow installation or run:

```text
portal login profile
credential_ref
integration_ref
profile_ref
GSTIN
period
recipient
approval preference
schedule
```

The `composer_service` detects missing requirements. The `conversation_service`
asks the user. The `external_integration_service` performs integration/profile
setup.

## Scenario 1: New User With Template

Goal:

```text
New user signs up, selects a ready template/playbook, completes required setup,
and installs the workflow.
```

Flow:

```text
User opens app
  -> user_service registers/logs in user
  -> conversation_service creates onboarding conversation
  -> workflow_metadata_service lists templates/playbooks
  -> frontend shows template catalog

User selects template
  -> conversation_service records template selection
  -> composer_service receives account_id + user_id + template_id
  -> workflow_metadata_service loads template version and capability requirements
  -> composer_service checks required inputs/integrations/profiles
  -> external_integration_service returns available integration_ref/credential_ref/profile_ref
```

If requirements are missing:

```text
composer_service returns missing_requirements
  -> conversation_service asks user for required input or connection
  -> external_integration_service handles OAuth/guided portal login/profile setup
  -> conversation_service resumes composer after user completes setup
  -> composer_service checks requirements again
```

When requirements are complete:

```text
composer_service creates final WorkflowJson
  -> workflow_metadata_service validates WorkflowJson and capability usage
  -> workflow_provisioning_service creates workflow_installation
  -> workflow_provisioning_service stores pinned workflow version/config
  -> conversation_service confirms workflow is ready
```

Code rule:

```text
Selecting a template does not directly create a run.
It creates a workflow installation only after composer confirms requirements.
```

## Scenario 2: New User Without Template

Goal:

```text
New user gives a natural command instead of choosing a template.
Example: "Download GST report and send it to Shivam on WhatsApp."
```

Flow:

```text
User sends command
  -> conversation_service stores message
  -> composer_service reads command and account context
  -> workflow_metadata_service provides capability registry and available templates
  -> composer_service maps intent to required capabilities
```

Capability examples:

```text
browser.ensure_login
browser.portal_action
artifact.promote
connector.send_message
human.approval
extraction.parse_artifact
```

Requirement check:

```text
composer_service asks external_integration_service:
  - is GST profile available?
  - is WhatsApp/email/Slack integration available?
  - is recipient known?
  - are required account inputs available?
```

If missing:

```text
composer_service returns missing_requirements
  -> conversation_service asks user
  -> external_integration_service sets up required integration/profile
  -> composer_service resumes once requirements are satisfied
```

When complete:

```text
composer_service creates WorkflowJson
  -> workflow_metadata_service validates it
  -> workflow_provisioning_service optionally saves it as workflow_installation
  -> workflow_invocation_service may invoke it immediately if user asked to run now
```

Code rule:

```text
No-template commands always pass through composer_service before provisioning or invocation.
```

## Scenario 3: Existing User Opens App

Goal:

```text
Existing user logs in and sees conversations, installed workflows, active runs,
and available templates.
```

Flow:

```text
User opens app
  -> user_service validates session/JWT
  -> conversation_service loads active/recent conversations
  -> workflow_provisioning_service loads workflow installations
  -> workflow_runtime_monitoring_service loads active/recent run/runtime state
  -> workflow_metadata_service loads templates/playbooks and version metadata
  -> workflow_output_service loads recent run/conversation files when needed
```

Code rule:

```text
Dashboard loading is read-oriented. It should not trigger runtime execution.
```

## Scenario 4: Existing User Runs Installed Workflow

Goal:

```text
Existing user runs a previously installed workflow.
```

Flow:

```text
User clicks Run Now
  -> workflow_invocation_service receives workflow_installation_id
  -> workflow_invocation_service dedupes trigger by idempotency key
  -> workflow_provisioning_service loads installed workflow config
  -> external_integration_service checks required refs are still valid
```

If refs are valid:

```text
workflow_metadata_service compiles pinned WorkflowJson into RunPlan
  -> workflow_provisioning_service creates workflow_run/workflow_run_step/workflow_run_action
  -> workflow_provisioning_service stores compiled RunPlan reference/payload
  -> workflow_invocation_service publishes RUN_REQUESTED through QueuePort
  -> workflow_runtime_monitoring_service routes run to account runtime
```

If refs are expired or missing:

```text
workflow_invocation_service rejects or pauses invocation
  -> conversation_service asks user to reconnect or re-login
  -> external_integration_service refreshes connection/profile
  -> user retries run after setup is complete
```

Code rule:

```text
workflow_invocation_service owns trigger intake.
workflow_provisioning_service creates run records when invocation requests it.
```

## Scenario 5: Existing User Custom Command

Goal:

```text
Existing user asks for a new/custom workflow through chat, WhatsApp, voice, or API.
```

Flow:

```text
User sends custom command
  -> conversation_service stores message
  -> composer_service interprets intent
  -> workflow_metadata_service supplies templates/capabilities/schema
  -> external_integration_service supplies available refs and missing setup
```

If command maps to existing template:

```text
composer_service uses template as starting point
  -> composer_service fills user-specific inputs
  -> composer_service asks for missing requirements
  -> workflow_provisioning_service installs or updates prepared workflow
```

If command requires custom workflow:

```text
composer_service creates new WorkflowJson
  -> workflow_metadata_service validates schema and capabilities
  -> workflow_provisioning_service saves installation if reusable
  -> workflow_invocation_service invokes if user wants immediate execution
```

Code rule:

```text
Custom command does not bypass composer_service.
```

## Scenario 6: Scheduler Event With Template Or Installation

Goal:

```text
Scheduled workflow runs without the user opening the app.
```

Flow:

```text
scheduler_service finds due schedule
  -> scheduler_service emits due trigger event
  -> workflow_invocation_service receives trigger
  -> workflow_invocation_service dedupes schedule event
  -> workflow_provisioning_service loads workflow_installation
  -> external_integration_service validates required refs
```

If ready:

```text
workflow_metadata_service compiles pinned WorkflowJson into RunPlan
  -> workflow_provisioning_service creates run records
  -> workflow_invocation_service publishes RUN_REQUESTED
  -> workflow_runtime_monitoring_service routes run
```

If not ready:

```text
workflow_invocation_service marks invocation WAITING_FOR_SETUP
  -> conversation_service creates user-visible setup prompt
  -> notification_service sends platform reminder
```

Code rule:

```text
scheduler_service never creates workflow_run directly.
It only emits due trigger events to workflow_invocation_service.
```

## Scenario 7: Event Trigger Without Installed Workflow

Goal:

```text
An inbound WhatsApp/voice/API command asks for work that does not reference an
installed workflow.
```

Flow:

```text
Inbound command arrives
  -> conversation_service normalizes channel message
  -> workflow_invocation_service classifies trigger as raw command
  -> workflow_invocation_service routes raw command back to conversation/composer
  -> composer_service creates or requests WorkflowJson
```

Then same as no-template flow:

```text
composer_service checks requirements
  -> user_interaction_service stores the durable setup request
  -> conversation_service presents it through the active channel
  -> external_integration_service completes setup
  -> workflow_provisioning_service installs/prepares workflow
  -> workflow_invocation_service invokes only after workflow is ready
```

Code rule:

```text
Raw event commands cannot create runtime jobs directly.
They must become validated WorkflowJson first.
```

## Scenario 8: Runtime Needs User Input During Execution

Goal:

```text
Runtime needs OTP, approval, manual takeover, or clarification while a run is active.
```

Flow:

```text
Account runtime emits USER_INPUT_REQUIRED
  -> workflow_runtime_monitoring_service receives runtime event
  -> workflow_runtime_monitoring_service reduces runtime/run state
  -> workflow_provisioning_service marks run WAITING_FOR_USER
  -> user_interaction_service creates durable pending user action
  -> conversation_service presents the action
  -> notification_service sends platform prompt if needed
```

User responds:

```text
user_interaction_service records the response
  -> conversation_service validates channel/session context
  -> workflow_runtime_monitoring_service sends RUN_RESUME to runtime queue
  -> account runtime resumes from checkpoint
```

Code rule:

```text
Runtime user input is not composer work unless the workflow itself must change.
```

## Scenario 9: Runtime Execution And Output

Goal:

```text
Runtime completes a run and files/results are visible to the user.
```

Flow:

```text
Account runtime executes RunPlanAction records
  -> runtime writes files to mounted durable workspace
  -> runtime emits ARTIFACT_CREATED / ACTION_COMPLETED / RUN_COMPLETED
  -> workflow_runtime_monitoring_service receives events
  -> workflow_output_service registers run files and metadata
  -> workflow_provisioning_service marks run completed/failed
  -> notification_service or external_integration_service sends final result
  -> conversation_service shows completion message
```

File categories:

```text
Run files: files created by workflow execution.
Conversation files: files uploaded/generated inside user conversation.
```

Code rule:

```text
Runtime writes files. workflow_output_service records and exposes them.
```

## Implementation Flow Summary

### Template setup path

```text
conversation_service
  -> composer_service
  -> workflow_metadata_service
  -> external_integration_service
  -> workflow_provisioning_service
```

### Custom command setup path

```text
conversation_service
  -> composer_service
  -> workflow_metadata_service
  -> external_integration_service
  -> workflow_provisioning_service
```

### Run path

```text
workflow_invocation_service
  -> workflow_provisioning_service
  -> workflow_metadata_service
  -> QueuePort
  -> workflow_runtime_monitoring_service
  -> account runtime
```

### Runtime event path

```text
account runtime
  -> workflow_runtime_monitoring_service
  -> workflow_provisioning_service
  -> workflow_output_service
  -> conversation_service / notification_service / external_integration_service
```

## Code Ownership Checklist For Agents

Before adding code, identify which case applies:

| If code is about... | Put it in... |
|---|---|
| login/register/account | `user_service` |
| chat messages, prompts, approvals | `conversation_service` |
| command to workflow JSON | `composer_service` |
| checking missing integrations before workflow JSON | `composer_service` via `ExternalIntegrationPort` |
| OAuth, profile, credential refs | `external_integration_service` |
| templates, versions, capability manifests, compiler | `workflow_metadata_service` |
| user selected template after requirements complete | `workflow_provisioning_service` |
| run now, schedule due, WhatsApp trigger, voice trigger | `workflow_invocation_service` |
| run rows, step rows, action rows, runtime job request | `workflow_provisioning_service` |
| runtime heartbeat/event/deadletter/restart | `workflow_runtime_monitoring_service` |
| files/artifacts/download metadata | `workflow_output_service` |
| platform notification delivery | `notification_service` |

Do not cross these boundaries by importing repositories or models from another
service directly. Use ports/interfaces so the modules can become independent
services later.
