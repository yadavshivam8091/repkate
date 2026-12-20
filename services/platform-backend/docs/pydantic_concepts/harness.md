# Pydantic AI Harness — Extension Capability Library

The official companion library to pydantic-ai core. Core ships the agent loop + fundamental
capabilities (web search, thinking, MCP). Harness ships standalone batteries you pick and
choose: code mode, filesystem, guardrails, memory, subagents.

**Install:** `uv add pydantic-ai-harness`

See: https://pydantic.dev/docs/ai/harness/

---

## Key capabilities

| Capability | What it does |
|---|---|
| **Code Mode** | Wraps tools into a `run_code` tool, sandboxed by Monty. Model writes Python that calls tools with loops, conditionals, `asyncio.gather`, local filtering — N tool calls in one LLM round-trip. |
| **FileSystem** | Sandboxed file access scoped to a root dir. Read/write/edit/search. Rejects path traversal. `.git/` and secrets read-only by default. |
| **Shell** | Command execution in a subprocess. Gated by allowlists, denylists, timeouts, optional env-var stripping. |
| **Subagents** | Delegates subtasks to specialized child agents via a delegate tool. |
| **Memory** | Persistent, namespaced notebook for agents. On-demand search, concurrency-safe stores. |
| **Guardrails** | Validates user input before a run and model output after. Block or redact with structured results. |
| **Context** | Auto-loads `CLAUDE.md` / `AGENTS.md` + repo structure so agent starts oriented. |
| **Planning** | Breaks complex tasks into structured plans before execution, tracks progress. |
| **Dynamic Workflow** | Orchestrates sub-agents from model-written Python script — fan-out, chaining, voting in one tool call. |
| **Compaction** | Sliding-window trimming, LLM-powered summarization of older messages to stay within token limits. |
| **Step Persistence** | Save and restore full conversation state; snapshot, resume, fork a run. |
| **Cache Stability Monitor** | Warns when prompt-cache hit drops between requests. |
| **Managed Prompt** | Version, label, and roll out prompts from Logfire UI without redeploying. |
| **Exa Search** | Web research via Exa API: web_search, get_page, deep_search with cited answers. |

## Build your own

Any Harness capability can serve as a reference for building custom ones. Publish as `pydantic-ai-<name>` package. The [Custom Capabilities](https://pydantic.dev/docs/ai/capabilities/custom/) doc covers subclassing `AbstractCapability`.

## What goes where

| Pydantic AI Core | Pydantic AI Harness |
|---|---|
| Agent loop, model providers | Standalone capabilities |
| Capabilities requiring model/framework support (image gen, compaction) | Building blocks (filesystem, shell, guardrails, memory) |
| Fundamental capabilities (web search, thinking, MCP) | Capabilities still finding their final shape |
| Strict versioning | 0.x — APIs still stabilizing |
