I have removed the connector architecture details and workflow engine details as requested. This version focuses on:

* Chatbot architecture
* Frontend ↔ Backend streaming
* Agent responsibilities
* Tool calling flow (assuming you already have tool details)
* Intent analysis
* Orchestration
* Workflow authoring
* Template-based workflow creation
* Information queries
* Execution actions
* Clarification handling

---

# AI Chat Workflow Assistant Architecture

## 1. Chatbot Architecture

### Frontend

**Tech Stack**

* Next.js
* Assistant UI
* AG-UI Protocol
* TanStack Query
* Zustand

Responsibilities:

* Chat interface
* Render AI responses
* Render dynamic cards
* Show agent progress
* Show clarification requests
* Show workflow previews
* Show execution status

Frontend communicates with backend through:

```
Next.js Chat UI

        |
        |
        v

AG-UI Stream

        |
        |
        v

FastAPI Backend
```

---

# Backend Architecture

## FastAPI Responsibilities

* Handle chat requests
* Maintain conversation context
* Execute agents
* Stream agent events to frontend
* Manage tool calls
* Persist conversation history
* Handle user/session context

Flow:

```
User Message

      |

FastAPI

      |

Orchestrator

      |

Agents

      |

Tools

      |

Events Stream

      |

AG-UI

      |

Frontend Cards/UI
```

---

# 2. Agent Architecture

The system contains the following agents:

```
                    User Message

                         |

                         v

              Intent Analysis Agent

                         |

                         v

                Orchestrator Agent

          ┌──────────────┼───────────────┐

          v              v               v

 Workflow Authoring   Information    Execution
     Agent              Agent          Agent


          |

          v

 Template Agent
```

---

# 1. Intent Analysis Agent

## Goal

Understand exactly what the user wants before taking action.

This agent converts natural language into a structured intent.

---

## Responsibilities

### Intent Understanding

* Analyze user request.
* Identify user goal.
* Determine operation type.

Examples:

```
Create workflow

Edit workflow

Show workflow

Show runs

Start workflow

Deploy workflow
```

---

### Intent Summary Generation

Create a structured summary.

Example:

```json
{
 "intent":"create_workflow",

 "summary":
 "Create daily customer notification workflow",

 "entities":{
    "trigger":"new_customer_created",
    "action":"send_notification"
 }
}
```

---

### Extract Required Information

Identify:

* Workflow type
* Required inputs
* User requirements
* Missing details

Example:

Missing:

```
Slack channel
Message content
Schedule timing
```

---

### Clarification Handling

If required information is missing:

* Generate clarification request.
* Ask user targeted questions.
* Wait for user response.
* Update intent summary.

Example:

User:

> Create Slack notification

Agent:

```
Which Slack channel should receive notifications?
```

---

### Capability Requirement Detection

Identify required capabilities.

Example:

```
Need:

- Slack notification
- Schedule trigger
- User input
```

---

## Output

Intent Summary:

```json
{
 "intent":"",
 "summary":"",
 "entities":{},
 "missing_information":[],
 "required_capabilities":[],
 "ready":true
}
```

---

# 2. Orchestrator Agent

## Goal

Analyze intent summary and decide the next action.

The orchestrator is the decision maker.

---

## Responsibilities

### Analyze Intent Summary

Example:

Input:

```json
{
"intent":"create_workflow"
}
```

---

### Route Request

Based on intent:

```
Create/Edit workflow

        |
        v

Workflow Authoring Agent


Create from template

        |
        v

Template Agent


Show workflow/runs

        |
        v

Information Agent


Start/deploy workflow

        |
        v

Execution Agent
```

---

### Manage Agent Flow

The orchestrator manages:

* Agent sequence
* Context passing
* Tool execution flow
* Error handling
* User interaction loops

Example:

```
Intent Analysis

       |

Workflow Agent

       |

Validation

       |

Save Draft

       |

Response
```

---

### Maintain Execution Context

Pass:

* User information
* Account/workspace
* Conversation history
* Intent summary
* Previous agent outputs

---

# 3. Workflow Authoring Agent

## Goal

Create and modify workflows based on user requirements.

---

## Responsibilities

### Create Workflow

Input:

```
Intent Summary
User Request
```

Output:

```
Workflow JSON
```

---

### Edit Existing Workflow

Input:

```
Existing Workflow

+
User Change Request
```

Output:

```
Updated Workflow JSON
```

---

### Replace Workflow

Generate a new workflow definition.

---

### Explain Workflow

Convert workflow definition into human-readable explanation.

---

### Workflow Creation Flow

```
User Request

      |

Intent Summary

      |

Workflow Authoring Agent

      |

Generate Workflow

      |

Validation

      |

Save Draft

      |

Return Result
```

---

# 4. Template Agent

## Goal

Create workflows using predefined templates.

Unlike normal authoring, templates already contain workflow structure.

---

## Responsibilities

### Template Selection

Input:

```
Template ID

+
User Requirements
```

Example:

```
Customer onboarding template
Invoice reminder template
Slack notification template
```

---

### Template Customization

The agent modifies template values based on user requirements.

Example:

Template:

```
Send notification workflow
```

User:

```
Send to finance team every Monday
```

Agent updates:

```
Schedule

Destination

Message
```

---

### Validation

After applying template:

Check:

* Required inputs
* Missing values
* Required capabilities
* Configuration completeness

---

### Clarification

If template requires information:

Example:

Template requires:

```
Email address
Slack channel
Schedule
```

Agent asks:

```
Which Slack channel should be used?
```

---

### Final Output

```
Completed Workflow JSON

+

Validation Result

+

Missing Information (if any)
```

---

# 5. Information Agent

## Goal

Answer questions about existing system information.

This is a read-only agent.

---

## Responsibilities

Handle queries like:

```
Show workflows

Show workflow details

Show current runs

Show previous runs

Show deployment status

Explain workflow status
```

---

## Flow

```
User Question

      |

Intent Analysis

      |

Information Agent

      |

Tool Call

      |

Return Data

      |

UI Card
```

---

# 6. Execution Agent

## Goal

Perform workflow actions.

---

## Responsibilities

Handle:

```
Start workflow

Stop workflow

Retry workflow

Deploy workflow

Check execution status
```

---

## Flow

```
User Request

      |

Intent Analysis

      |

Execution Agent

      |

Tool Call

      |

Execution Event Stream

      |

UI Update
```

---

# 3. Frontend Streaming Architecture

Backend does not send only text.

It sends structured events.

Example:

```
agent.started

intent.completed

workflow.generated

validation.started

clarification.required

tool.started

tool.completed

workflow.saved

execution.started
```

---

# Event Flow Example

User:

```
Create Slack notification workflow
```

Backend:

```
intent.started

        |

intent.completed

        |

workflow.agent.started

        |

workflow.generated

        |

validation.started

        |

clarification.required
```

Frontend renders:

```
Creating workflow...

✓ Understanding request

✓ Generated workflow

⚠ Need more information

[Select Slack Channel]
```

---

# Clarification Card Architecture

Backend emits:

```json
{
"type":"clarification.required",

"data":{
 "question":
 "Which Slack channel should receive messages?",

 "options":[
   "#general",
   "#engineering"
 ]
}
}
```

Frontend maps:

```
clarification.required

          |

          v

ClarificationCard
```

---

# Final Responsibility Summary

| Component                | Responsibility                                                            |
| ------------------------ | ------------------------------------------------------------------------- |
| Intent Analysis Agent    | Understand user, create intent summary, detect missing information        |
| Orchestrator Agent       | Analyze intent summary, route to correct agent, manage flow               |
| Workflow Authoring Agent | Create/edit workflow definitions                                          |
| Template Agent           | Generate workflow from predefined templates, validate, ask missing inputs |
| Information Agent        | Answer read-only questions about workflows/runs/status                    |
| Execution Agent          | Start/deploy/retry workflow actions                                       |
| FastAPI                  | Agent execution, streaming, session handling                              |
| AG-UI                    | Stream events to frontend                                                 |
| Assistant UI             | Render chat and dynamic cards                                             |

This architecture keeps the AI reasoning layer separate from the UI layer and gives you a clean path to add future agents like planner, code generation, reviewer, and autonomous execution.


For your use case, I would **not make Template Agent a separate top-level agent**. It should be a **capability inside the Workflow Authoring Agent**.

Reason: a template is just another way to create a workflow. The final responsibility is still:

> Generate/modify workflow definition → validate → save draft

So the architecture becomes simpler.

---

## Recommended Architecture

```text
User
 |
 v
Intent Analysis Agent
 |
 v
Orchestrator
 |
 v
Workflow Authoring Agent
 |
 ├── Normal Creation Flow
 |
 ├── Template-Based Creation Flow
 |
 ├── Edit Flow
 |
 └── Replace Flow
```

---

## Workflow Authoring Agent Internally

Think of it as having modes:

```text
Workflow Authoring Agent

    |
    |
    +-- Create Mode
    |
    +-- Template Mode
    |
    +-- Edit Mode
    |
    +-- Replace Mode
```

---

# Example 1: Normal Creation

User:

> Create a workflow that sends Slack alerts when a payment fails

Flow:

```text
Intent Agent

↓

Orchestrator

↓

Workflow Authoring Agent

↓

Generate workflow JSON

↓

Validate

↓

Save Draft
```

---

# Example 2: Template Creation

User:

> Create customer onboarding workflow

Intent Agent detects:

```json
{
 "intent":"create_workflow",
 "source":"template",
 "template_type":"customer_onboarding"
}
```

Flow:

```text
Intent Agent

↓

Orchestrator

↓

Workflow Authoring Agent

↓

Template Tool

↓

Get Template

↓

Customize Template

↓

Validate

↓

Save Draft
```

The Template Tool can return:

```json
{
 "template_id":"customer_onboarding_v1",

 "workflow_json":{
    ...
 }
}
```

Then the Workflow Authoring Agent adapts it.

---

# Why not separate Template Agent?

If you do:

```text
Orchestrator

    |
    +---- Workflow Agent
    |
    +---- Template Agent
```

you create duplicate responsibilities:

Both need to:

* Understand workflows
* Modify JSON
* Handle missing fields
* Validate
* Save drafts

Soon you get:

```
Workflow Agent
    validate workflow

Template Agent
    validate workflow

API Import Agent
    validate workflow
```

This becomes duplicated logic.

---

# Better Separation

Agents should handle **reasoning**.

Services/tools should handle **operations**.

So:

```text
Workflow Authoring Agent

        |
        |
        +---- Template Retrieval Tool
        |
        +---- Workflow Validation Service
        |
        +---- Save Draft Service
```

---

# Updated Agent List

```text
1. Intent Analysis Agent

2. Orchestrator

3. Workflow Authoring Agent
      |
      ├── Create workflow
      ├── Edit workflow
      ├── Replace workflow
      ├── Template-based workflow creation


4. Information Agent

5. Execution Agent
```

---

# When would Template Agent become separate?

Only if templates become a completely different domain.

Example:

```
Template Agent

- Recommend templates
- Search marketplace
- Compare templates
- Generate template descriptions
- Manage template library
```

Then it makes sense.

But for:

> "Use this template and create my workflow"

keep it inside Workflow Authoring.

This keeps your system smaller, easier to maintain, and aligns better with Pydantic AI + FastAPI architecture.

---

# Resolved Architecture — Intent Schema Registry + Deterministic Orchestrator

This is the agreed contract between the agents. It keeps each agent's job separate while
guaranteeing intent is interpreted exactly once.

## Intent Agent — classify → fetch schema → fill

The intent agent's base prompt stays small. It does **not** list all fields for every
operation. Instead:

```
1. CLASSIFY   → what operation is this?  create_workflow | edit_workflow | run | info | deploy …
2. FETCH      → a tool loads the TYPED SCHEMA for that operation (from intent_schemas/)
3. FILL       → structured output against the fetched schema (enforced, not hoped)
```

Why fetch instead of baking schemas into the prompt: **structure beats prose, and a fetched
schema is structure that lives as data, not prompt tokens.** The base prompt stays lean, each
operation owns its own schema, and adding a new agent later needs zero prompt change — only a
new schema file. This is also why the intent agent generalizes across workflow / run /
execute / info: the operation-specific fields never touch its base prompt.

Alongside classification the intent agent does **information gathering**:

- **World facts → look up via tools, never guess:** is the capability available? is the
  account connected? does the trigger/source produce the field a condition needs?
  (`capability_port`). The LLM must not assert "we support email" from memory.
- **Intent facts → ask the user:** what "high priority" means, which channel, what message.
  Unknown required values are marked `MISSING(question)` and batched into ONE clarification
  card, never asked serially.

## The handoff: a typed IntentSummary (NOT workflow JSON)

The intent agent hands the orchestrator/authoring a **typed summary**, not a prose sentence
and not a workflow. Authoring still owns "how to build the JSON" — but it builds from typed
fields, so nothing gets re-interpreted.

```
IntentSummary {
  type: "create_workflow",                 // or edit_workflow + edit_kind
  schedule:  { cron: "..." } | null,        // trigger field added here later; local to this schema
  needs: [ { capability, available, connected } ],
  condition: { field, op, value | MISSING(question) },   // ← THE INVARIANT: condition is DATA, never prose
  values:    { ... resolved user inputs ... },
  missing:   [ ... ],
  blockers:  [ ... ]                         // relayed from the gate, never inferred
}
```

**The one non-negotiable:** the `condition` is a typed field in the create/edit schema, never
a prose description. This lives in the workflow agent's schema (fetched on demand), so
"condition as data" and "each agent owns its intent schema" are the same decision.

**Schema not found** → deterministic `unsupported` outcome ("I can't do that yet"). No
schema = no structured output = do not free-form.

## Orchestrator — deterministic router + flow coordinator (not an LLM today)

By the time a message reaches the orchestrator, intent is already resolved and typed. So
routing is a **deterministic switch on `type`** — no LLM, no re-reading the message. But the
orchestrator is still a real component, owning:

- **Dispatch + context passing** — hands the typed IntentSummary (not the raw message) to the
  right agent.
- **Pending-operation lifecycle** — persists "clarification needed" and resumes it on the
  user's answer (the persisted-operation model; fixes retry/continue).
- **Flow sequencing + error handling** across gather → author → validate → save.
- **Upgrade seam** — the day routing itself needs judgment (planner vs. code-gen vs.
  reviewer), this same seam grows an LLM-router path. Keep the seam; don't pay for the LLM now.

## The one-line rule

> **Intent decides WHAT** (classify + resolve into a typed schema).
> **Orchestrator decides WHERE + manages flow** (deterministic).
> **The target agent does HOW** (build the JSON from the typed summary).
> Interpretation happens exactly once, in intent. Everything after is deterministic, and no
> component ever re-reads the user's original words.

---

chat-engine/

app/

├── api/
│
│   ├── chat.py
│   ├── stream.py
│   └── conversations.py
│


├── runtime/
│
│   ├── agent_runtime.py
│   ├── context.py
│   └── session.py
│


├── agents/
│
│   ├── intent_agent.py
│   ├── orchestrator.py
│   ├── workflow_agent.py
│   ├── template_agent.py
│   ├── information_agent.py
│   └── execution_agent.py
│


├── intent_schemas/               # typed schema per operation type; each owned by its agent
│   │                             # the intent agent fetches the right one, never bakes them in
│   ├── registry.py               # type -> schema lookup; "not found" -> unsupported outcome
│   ├── create_workflow.py        # (owned by workflow agent) incl. condition as a TYPED field
│   ├── edit_workflow.py          # (owned by workflow agent) edit_kind + typed condition
│   ├── run.py                    # (owned by execution agent)
│   ├── deploy.py                 # (owned by execution agent)
│   └── info_query.py             # (owned by information agent)
│
│
├── tools/
│
│   ├── intent_schema_port.py     # the ONE tool the intent LLM calls: fetch_intent_schema(type)
│   ├── workflow_port.py
│   ├── information_port.py
│   ├── execution_port.py
│   └── capability_port.py
│


├── events/
│
│   ├── event_bus.py
│   ├── event_schema.py
│   └── agui_stream.py
│


├── memory/
│
│   ├── conversation_store.py
│   └── context_manager.py
│


└── prompts/
    |
    ├── intent_prompt.md
    ├── orchestrator_prompt.md
    └── workflow_prompt.md
