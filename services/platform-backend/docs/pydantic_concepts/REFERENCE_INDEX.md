# Pydantic AI — Reference Index

All pydantic-ai documentation links with descriptions. Every concept doc maps to links below.

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/overview/ | Main overview: install, quick start, hello world |
| https://pydantic.dev/docs/ai/overview/install/ | Installation: pydantic-ai vs pydantic-ai-slim |
| https://pydantic.dev/docs/ai/overview/native-tools/ | Native tools: provider-built tools (web search, file search, code execution) |

---

## Core Concepts

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/core-concepts/agent/ | Agent construction: models, deps, instructions, system_prompt, run modes, model_settings, retries, usage limits, concurrency |
| https://pydantic.dev/docs/ai/core-concepts/output/ | Structured output: output_type, discriminated unions, tool output, streamed output, output functions |
| https://pydantic.dev/docs/ai/core-concepts/dependencies/ | Dependency injection: deps_type, RunContext, sharing deps across tools and agents |
| https://pydantic.dev/docs/ai/tools-toolsets/tools/ | Function tools: @agent.tool, @agent.tool_plain, schema extraction, tool output, registering via constructor |
| https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/ | Advanced tools: custom schemas, dynamic tools, retries, tool search, tool prepare, tool output |
| https://pydantic.dev/docs/ai/tools-toolsets/toolsets/ | Toolsets: managing collections of tools, MCP integration, combining toolsets |
| https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/ | Deferred tools: HITL approval, ToolApproved/ToolDenied, conditional approval, multi-tool approval |
| https://pydantic.dev/docs/ai/core-concepts/message-history/ | Messages & history: multi-turn, message_history, system_prompt vs instructions, history processing, injection |
| https://pydantic.dev/docs/ai/core-concepts/hooks/ | Lifecycle hooks: before/after run, model request, tool call hooks, ordering, error handling |
| https://pydantic.dev/docs/ai/core-concepts/agent-spec/ | Agent specs: defining agents in YAML/JSON config files, from_yaml, from_json |

## Streaming & Events

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/core-concepts/output/#streamed-results | Stream text and structured output token-by-token |
| https://pydantic.dev/docs/ai/core-concepts/agent/#streaming-events-and-final-output | run_stream_events, event types, event_stream_handler |
| https://pydantic.dev/docs/ai/core-concepts/agent/#iterating-over-an-agents-graph | agent.iter() — manual graph iteration, node-by-node control |

## Model Settings & Error Handling

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/api/pydantic-ai/settings/ | ModelSettings: temperature, max_tokens, top_p, timeout, seed, frequency_penalty, presence_penalty |
| https://pydantic.dev/docs/ai/models/openai/ | OpenAI models: OpenAIChatModel, OpenAIChatModelSettings, reasoning_effort |
| https://pydantic.dev/docs/ai/models/anthropic/ | Anthropic models: AnthropicModel, AnthropicModelSettings |
| https://pydantic.dev/docs/ai/models/overview/ | All supported models and providers |
| https://pydantic.dev/docs/ai/api/pydantic-ai/exceptions/ | Exceptions: OutputValidationError, UnexpectedModelBehavior, UsageLimitExceeded, ModelRetry |

## Testing & Evals

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/guides/testing/ | Unit testing with TestModel, FunctionModel, Agent.override, ALLOW_MODEL_REQUESTS, pytest fixtures |
| https://pydantic.dev/docs/ai/models/test/ | TestModel API: custom_result_text, call_tools, custom_result_args, last_model_request_parameters |
| https://pydantic.dev/docs/ai/models/function/ | FunctionModel: custom LLM simulation for tests |
| https://pydantic.dev/docs/ai/evals/evals/ | Eval framework for measuring agent accuracy and performance |

## Capabilities

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/capabilities/overview/ | Capabilities overview: composable behavior bundles, built-in list, provider-adaptive tools |
| https://pydantic.dev/docs/ai/capabilities/custom/ | Building custom capabilities via subclassing AbstractCapability |
| https://pydantic.dev/docs/ai/capabilities/thinking/ | Thinking/reasoning capability |
| https://pydantic.dev/docs/ai/capabilities/web-search/ | Web search capability (native + local fallback) |
| https://pydantic.dev/docs/ai/capabilities/web-fetch/ | Web fetch capability |
| https://pydantic.dev/docs/ai/capabilities/image-generation/ | Image generation capability |
| https://pydantic.dev/docs/ai/capabilities/mcp/ | MCP (Model Context Protocol) capability |
| https://pydantic.dev/docs/ai/capabilities/compaction/ | Compaction (context window management) |
| https://pydantic.dev/docs/ai/capabilities/on-demand/ | On-demand capabilities (lazy loading) |
| https://pydantic.dev/docs/ai/capabilities/tool-search/ | Tool search capability |
| https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/ | Durable execution: DBOS, Temporal, Prefect integration |

## Harness (Extension Library)

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/harness/ | Pydantic AI Harness: standalone capabilities library — Code Mode, FileSystem, Shell, Guardrails, Memory, Subagents, Context, Planning, Compaction, Media, Dynamic Workflow, ACP |

## Multi-Agent

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/guides/multi-agent-applications/ | Multi-agent patterns: delegation, programmatic hand-off, graphs, deep agents |

## Graphs

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/graph/graph/ | Pydantic Graph: BaseNode, GraphBuilder, stateful graphs, GenAI agent graphs, mermaid diagrams, dependency injection |
| https://pydantic.dev/docs/ai/graph/builder/ | Graph builder: steps, nodes, edges, visualization, advanced execution control |

## MCP (Model Context Protocol)

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/mcp/overview/ | MCP overview: server, client, transport |
| https://pydantic.dev/docs/ai/mcp/client/ | MCP client: connecting to MCP servers |

## Embeddings & RAG

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/guides/embeddings/ | Embeddings: Embedder, RAG pipeline, providers (OpenAI/Google/Cohere/VoyageAI/Bedrock/local), chunking, rerankers |
| https://pydantic.dev/docs/ai/examples/rag | End-to-end RAG example with vector storage and retrieval |
| https://pydantic.dev/docs/ai/examples/flight-booking/ | Flight booking: multi-agent delegation + hand-off + usage limits + output validators |
| https://pydantic.dev/docs/ai/examples/ag-ui/ | AG-UI server example: Starlette, FastAPI, tool approval, state sync |

## Observability & UI

| Link | Description |
|---|---|
| https://pydantic.dev/docs/ai/integrations/logfire/ | Logfire integration: tracing, monitoring, cost tracking, instrument_pydantic_ai |
| https://pydantic.dev/docs/ai/integrations/ui/ag-ui/ | AG-UI protocol: streaming frontend integration, state, tools, interrupts, events |
| https://pydantic.dev/docs/ai/integrations/ui/overview/ | UI adapter overview: trust model, message handling, file uploads |

---

## Local Concept Docs

| File | Covers | Key links |
|---|---|---|
| [agent_and_deps.md](agent_and_deps.md) | Agent construction, deps, instructions, run modes, model_settings | [agent](/docs/ai/core-concepts/agent/), [deps](/docs/ai/core-concepts/dependencies/) |
| [structured_output.md](structured_output.md) | Discriminated unions, output_type, inheritance | [output](/docs/ai/core-concepts/output/) |
| [tools_and_deps.md](tools_and_deps.md) | @agent.tool, tool_plain, schema extraction, port pattern | [tools](/docs/ai/tools-toolsets/tools/) |
| [messages_and_history.md](messages_and_history.md) | Multi-turn, message_history, system_prompt vs instructions | [messages](/docs/ai/core-concepts/message-history/) |
| [streaming.md](streaming.md) | run_stream, stream_text, stream_events | [streamed output](/docs/ai/core-concepts/output/#streamed-results) |
| [results_and_usage.md](results_and_usage.md) | RunResult, usage, limits, cost calculation | [usage](/docs/ai/api/pydantic-ai/usage/) |
| [deferred_tools.md](deferred_tools.md) | HITL approval, ToolApproved/Denied | [deferred tools](/docs/ai/tools-toolsets/deferred-tools/) |
| [model_settings_and_errors.md](model_settings_and_errors.md) | temperature, reasoning_effort, ModelRetry | [settings](/docs/ai/api/pydantic-ai/settings/), [exceptions](/docs/ai/api/pydantic-ai/exceptions/) |
| [testing.md](testing.md) | TestModel, FunctionModel, Agent.override | [testing](/docs/ai/guides/testing/) |
| [capabilities.md](capabilities.md) | Composable bundles, built-in ref, provider-adaptive | [capabilities](/docs/ai/capabilities/overview/) |
| [harness.md](harness.md) | Extension library (Code Mode, FileSystem, Guardrails, etc.) | [harness](/docs/ai/harness/) |
| [multi_agent.md](multi_agent.md) | Delegation, hand-off, graphs, deep agents | [multi-agent](/docs/ai/guides/multi-agent-applications/) |
| [graphs.md](graphs.md) | 🆕 BaseNode, GraphBuilder, stateful graphs, mermaid diagrams | [graph](/docs/ai/graph/graph/) |
| [embeddings.md](embeddings.md) | 🆕 Embedder, RAG pipeline, providers, rerankers | [embeddings](/docs/ai/guides/embeddings/) |
| [hooks_and_specs.md](hooks_and_specs.md) | 🆕 Lifecycle hooks, YAML/JSON agent specs | [hooks](/docs/ai/core-concepts/hooks/), [specs](/docs/ai/core-concepts/agent-spec/) |
| [durable_and_mcp.md](durable_and_mcp.md) | 🆕 Durable execution (DBOS/Temporal/Prefect), MCP | [durable](/docs/ai/capabilities/durable_execution/overview/), [MCP](/docs/ai/mcp/overview/) |
| [ag_ui.md](ag_ui.md) | 🆕 AG-UI integration: streaming, state, tool approval, events | [AG-UI](/docs/ai/integrations/ui/ag-ui/) |
