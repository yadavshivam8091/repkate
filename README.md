<div align="center">

<a href="https://repkate.com">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logo-lockup-dark.png">
    <img src="assets/brand/logo-lockup.png" alt="RepKate" height="64">
  </picture>
</a>

# RepKate

### Describe your work once. Get your app, always running.

**An agentic workflow platform for small businesses.** Type a request in plain English or Hindi. RepKate drafts a plan, you approve it, and it runs durably on a schedule, on events or on demand, with a person in the loop whenever it matters.

🌐 **[Landing page: repkate.com](https://repkate.com)** · [Architecture](#architecture) · [Repository map](#repository-map) · [Run locally](#run-locally) · [Design decisions](#design-decisions)

![Java 21](https://img.shields.io/badge/Java-21-orange) ![Python 3.12](https://img.shields.io/badge/Python-3.12-blue) ![TypeScript](https://img.shields.io/badge/TypeScript-5-3178c6) ![Temporal](https://img.shields.io/badge/Temporal-durable%20execution-black) ![Next.js](https://img.shields.io/badge/Next.js-15-black)

</div>

[![RepKate demo: describe an app, review the plan, and your team gets one place to work](docs/demo/repkate-demo.gif)](https://yadavshivam8091.github.io/repkate/demo/)

<div align="center"><sub>Describe an app → review the plan → your team's app. <b><a href="https://yadavshivam8091.github.io/repkate/demo/">Watch the 2-minute demo</a></b>. Recorded from a local build with a simulated engine and sample data.</sub></div>

---

## The problem

Small businesses run on repetitive work spread across a dozen tools: reconciling GST, chasing invoices, copying Shopify orders into Sheets, pinging customers on WhatsApp. Zapier-style builders expect the owner to think like an engineer: triggers, field mappings, edge cases. Chat-based AI agents are the opposite. They are easy to talk to, but you can't see or approve what they will do, and they don't survive a crash.

RepKate sits in between. **You describe the outcome, and RepKate builds an inspectable plan, waits for your approval, then executes it with the guarantees of a workflow engine.**

## How it works

```
 "Every morning, pull yesterday's Shopify orders into Google Sheets
  and WhatsApp me anything over ₹10,000"
                 │
                 ▼
 ┌──────────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐
 │ 1. Compose           │   │ 2. Review & approve  │   │ 3. Run, always       │
 │ LLM composer turns   │──▶│ Typed plan shown as  │──▶│ Temporal executes    │
 │ intent into a typed  │   │ steps + app UI.      │   │ each step, retries,  │
 │ plan (plan.v1),      │   │ Nothing executes     │   │ waits on approvals,  │
 │ validated against    │   │ until a human says   │   │ resumes after any    │
 │ the tool catalog     │   │ yes.                 │   │ crash.               │
 └──────────────────────┘   └──────────────────────┘   └──────────────────────┘
```

## What's inside

| | |
|---|---|
| 🧠 **Plan-then-execute agents** | An LLM composer emits a **typed, schema-validated plan**, not free-form tool calls. Bad plans fail at parse time, not at 3 a.m. |
| ✋ **Human-in-the-loop by design** | Approval gates and "ask a person" steps are first-class. They are Temporal signal waits that hold **zero worker slots** while waiting. |
| ♻️ **Durable execution** | A Java 21 Temporal engine. Every side effect is an activity with an idempotency key (`runId:opId`), so retries never double-send. |
| 🔌 **750+ apps, 7,600+ actions** | One `POST /v1/execute` contract in front of the open-source [Activepieces](https://github.com/activepieces/activepieces) piece catalog (754 MIT-licensed `@activepieces/piece-*` packages), plus hand-written custom connectors for India-specific depth (GST, Tally). See [Built on open source](#built-on-open-source). |
| 🤖 **Agents as data** | An agent is a JSON definition (instructions, tools, output schema), run by one generic agent loop with spend, step and deadline ceilings. A prebuilt agent and one written this morning take the same code path. |
| 🌐 **Browser automation** | A Playwright/Chromium kernel with recipe authoring and selector healing, for portals that have no API. |
| 📦 **165+ templates** | Ready-made workflows, for example TDS/26AS reconciliation and order sync, that users start from instead of a blank page. |
| 🗣 **Bilingual** | Requests in English or Hindi. |

## Architecture

```mermaid
flowchart LR
    U([User]) --> W[apps/web<br/>Next.js · assistant-ui · React Flow]
    W -->|REST + SSE| B[services/platform-backend<br/>FastAPI · SQLAlchemy · LLM composer]
    B -->|compile plan.v1| DB[(PostgreSQL)]
    B -->|StartWorkflow| T{{Temporal}}
    T --> E[services/workflow-engine<br/>Java 21 · Temporal SDK<br/>plan interpreter + poller]
    E -->|POST /v1/execute| C[services/connectors<br/>TypeScript · Activepieces runner]
    E -->|child workflow, queue: agent| A[services/ai-agents<br/>Python · Temporal · Pydantic AI]
    A -->|tool calls| C
    C --> X[(Shopify · Sheets · WhatsApp · Tally · 760+ more)]
    E -.->|gates, sessions| B
    B --> S[(MinIO / S3 artifacts)]
    B --> R[(Valkey / Redis)]
```

**Request lifecycle**

1. **Compose:** the backend's composer turns intent into a `plan.v1` document, validated against the capability catalog. The shared `packages/core/contracts` package guarantees compose time and run time validate identically.
2. **Approve:** the user reviews the plan and the generated app UI. Publishing compiles the plan once, so the engine holds no product semantics.
3. **Execute:** the Java engine walks the plan step by step. It evaluates conditionals and resolves `{{$.path}}` tokens in-workflow, and dispatches each step over HTTP from inside a Temporal activity.
4. **Poll triggers:** the poller claims due sources (`FOR UPDATE SKIP LOCKED`) and starts one run per record with `REJECT_DUPLICATE` dedupe, so a record is never processed twice.
5. **Agent steps:** these start `AgentRunWorkflow` as a child workflow. The loop alternates model turns and tool calls, pausing for approvals, and enforces `max_steps`, `max_spend` and a deadline on every pass.

## Repository map

```
repkate/
├── apps/
│   └── web/                     Next.js 15 app: chat composer, plan cards, workflow canvas, run timeline
├── services/
│   ├── platform-backend/        FastAPI: users, billing, conversations, composer, workflows, scheduler, catalog
│   ├── workflow-engine/         Java 21 + Temporal: plan.v1 interpreter and poll-source poller (one jar, two roles)
│   ├── ai-agents/               Python + Temporal: the generic agent loop and its definitions
│   └── connectors/              TypeScript: one execute API over Activepieces and custom connectors
├── packages/
│   ├── core/                    Shared Python: contracts (plan grammar, validators), capabilities, browser kernel
│   └── custom-connectors/       Hand-written connectors on the Activepieces pieces framework
├── deploy/                      Docker Compose (local/QA/prod), Caddy gateway, observability, backups, runbooks
└── assets/                      Brand and logo
```

| Component | Stack | Tests |
|---|---|---|
| `apps/web` | Next.js, React, TanStack Query, Zustand, Tiptap, React Flow, shadcn/ui, next-intl | – |
| `services/platform-backend` | Python 3.12, FastAPI, SQLAlchemy, Alembic, Pydantic | 161 test files |
| `services/workflow-engine` | Java 21, Spring Boot, Temporal Java SDK, virtual threads | 9 test classes, including replay tests |
| `services/ai-agents` | Python, Temporal Python SDK, Pydantic AI, jsonschema | 3 test files |
| `services/connectors` | TypeScript, Node, Activepieces pieces | 11 test files |
| `packages/core` | Python (uv workspace, `mypy --strict`), Playwright | 29 test files |

## Run locally

Prerequisites: Docker, Java 21, Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 20 with pnpm.

```bash
# 1. Infrastructure: Postgres, Valkey, MinIO, Temporal (+ UI), connector service, execution engine, Caddy
cd deploy
cp .env.example .env          # fill in an LLM provider key; everything else has local defaults
scripts/dev-up.sh             # Temporal UI → http://localhost:8233

# 2. Backend
cd ../services/platform-backend
uv sync --extra composer && uv run alembic upgrade head
uv run uvicorn repkate_backend.main:create_app --factory --reload --port 8000

# 3. Web
cd ../../apps/web
pnpm install && pnpm dev      # → http://localhost:3000
```

> **Notes from a fresh run of this snapshot**
> - The backend imports `pydantic-ai` at startup, so install with `uv sync --extra composer` and use `pydantic-ai-slim` 2.35 or newer.
> - Set `SECRETS_ENCRYPTION_KEY` (a Fernet key) and override the default LLM settings (`AUTHORING_LLM__*`, `CONVERSATION_LLM__*`, `COMPOSER_LLM__*`). A placeholder key is enough to boot; chat and the composer need a real one.
> - Seed the catalog before first use: `scripts/sync_capabilities.py --input "../connectors/catalog-json/*.json"`, then `seed_capability_classes.py`, `seed_capability_store.py`, `seed_provider_visibility.py` and `seed_templates.py --dir catalog/templates`.
> - `scripts/seed_mock_connections.py` defaults to a database on port 5432, so always pass `--database-url`.

Each component's README covers it in depth. The engine's README is the best place to start: [`services/workflow-engine/README.md`](services/workflow-engine/README.md).

## Design decisions

<details>
<summary><b>Why Temporal instead of a job queue (Celery/BullMQ)?</b></summary>

Workflows here wait for hours or days on human approvals, and they must resume exactly where they stopped after a deploy or crash. Temporal turns "wait for a signal" into a durable, slot-free await, and turns retries into policy instead of hand-written state machines. A queue would mean rebuilding a weaker Temporal on top of Postgres.
</details>

<details>
<summary><b>Why a typed plan instead of letting the agent call tools directly?</b></summary>

A plan can be **shown to a human, diffed, approved and replayed**; a stream of tool calls can't. It also moves failure left: the plan is validated against the catalog's JSON Schemas at compose time, so a malformed step never reaches a customer's Shopify store.
</details>

<details>
<summary><b>Why Java for the engine and Python for agents?</b></summary>

The engine is a long-lived, high-fan-out interpreter that benefits from Java's type system, sealed types for the plan AST, and virtual threads for outbound HTTP. Agents live where the model SDKs are. Both speak the same `POST /v1/execute` contract, so the engine's single `ExecutorPort` reaches connectors and agents alike, differing only by base URL.
</details>

<details>
<summary><b>Why wrap Activepieces instead of writing 700 integrations?</b></summary>

Integration breadth is a commodity; the hard part is making actions **safe for agents**: typed inputs and outputs, classified errors (`retry_after_sec`, non-retryable vs transient), credential adaptation, and idempotent execution. RepKate puts that contract in front of the open-source catalog and adds custom connectors only where Indian SMBs need depth.
</details>

<details>
<summary><b>How is the workflow sandbox kept deterministic?</b></summary>

`ai-agents/workflow.py` contains only the loop, awaits and dispatch. Model calls and I/O live in activities that are referenced **by name**, so importing the workflow can never pull an LLM SDK into Temporal's sandbox. A test enforces this rule on the file itself.
</details>

## Built on open source

RepKate stands on a lot of excellent open-source work, and the connector catalog in particular is **not** something built from scratch.

**Connectors: [Activepieces](https://github.com/activepieces/activepieces).** The connector service installs **754 `@activepieces/piece-*` packages** (MIT-licensed community pieces) and executes their actions. The `pieces-framework` is also the base for RepKate's own custom connectors in `packages/custom-connectors`, and `packages/core/tools/piece-importer` generates RepKate capability definitions from the pieces. Full credit to the Activepieces community for the breadth of integrations.

**What RepKate adds on top** (the original work in this repository):

| Area | What was built here |
|---|---|
| **Execution contract** | A single `POST /v1/execute` API with typed inputs and outputs, classified errors (retryable vs. terminal, `retry_after_sec`), credential adaptation and idempotent execution, in front of every connector and agent |
| **Plan compiler and contracts** | The `plan.v1` and `map.v1` grammar, the ref/template resolver and the shared validator that runs identically at compose time and run time |
| **Workflow engine** | The Java 21 Temporal interpreter and the poll-source poller with per-record dedupe and tenant fairness caps |
| **Agent runtime** | The definition-driven agent loop with approvals and spend, step and deadline ceilings |
| **Composer and product** | The LLM composer, human approval flow, run timeline, workflow-as-app UI, templates and bilingual (English/Hindi) experience |
| **Custom connectors** | India-specific depth that the upstream catalog lacks |

**Other open-source projects used:**

| Project | Used for | License |
|---|---|---|
| [Temporal](https://temporal.io) (Java and Python SDKs) | Durable workflow execution | MIT |
| [Spring Boot](https://spring.io/projects/spring-boot) | Workflow engine service | Apache-2.0 |
| [FastAPI](https://fastapi.tiangolo.com), [SQLAlchemy](https://www.sqlalchemy.org), [Alembic](https://alembic.sqlalchemy.org) | Platform backend | MIT |
| [Pydantic AI](https://ai.pydantic.dev) | LLM composer and agent turns | MIT |
| [Next.js](https://nextjs.org), [React](https://react.dev), [TanStack Query](https://tanstack.com/query), [Zustand](https://github.com/pmndrs/zustand) | Web app | MIT |
| [assistant-ui](https://github.com/assistant-ui/assistant-ui), [React Flow](https://reactflow.dev), [Tiptap](https://tiptap.dev), [shadcn/ui](https://ui.shadcn.com) | Chat composer, workflow canvas, rich input, components | MIT |
| [Playwright](https://playwright.dev) · optional [Stagehand](https://github.com/browserbase/stagehand) and [browser-use](https://github.com/browser-use/browser-use) adapters | Browser automation for sites without APIs | Apache-2.0 · MIT |
| [PostgreSQL](https://www.postgresql.org), [Valkey](https://valkey.io), [MinIO](https://min.io), [Caddy](https://caddyserver.com) | Data, queue/cache, object storage and gateway (run as separate services) | PostgreSQL · BSD-3 · AGPL-3.0 · Apache-2.0 |

License summaries are informational; each project's own license applies. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Status

RepKate is **pre-launch** and in active development. Early access is open on the landing page at [repkate.com](https://repkate.com). Known gaps are tracked honestly in each component's README. For example, the agent spend cap's default value is a placeholder, and only some of the 45 prebuilt agent definitions have production prompts.

## Author

Built by **Shivam Kumar**, Senior Backend & Agentic AI Engineer · [LinkedIn](https://linkedin.com/in/shivam-kumar-124858153) · [GitHub](https://github.com/yadavshivam8091)

<sub>© Shivam Kumar. RepKate's own source is published for reference and evaluation; all rights reserved. Third-party components remain under their own licenses (see [Built on open source](#built-on-open-source)).</sub>
