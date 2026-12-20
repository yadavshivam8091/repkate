"""Authoring-agent eval — runs the REAL `WorkflowAuthoringAgent` (production
class, production prompt, production `retries=2`) against the REAL catalog
database, and checks the specific regressions this session hand-fixed.

Why this replaced the old design: the authoring agent used to expose 16
granular tools (add_step/update_step/remove_step/... plus ask_clarification/
flag_blocked/request_confirmation/...). The operations-based refactor collapsed
that into ONE `apply_workflow_operations` tool + `ask_user`, but this eval was
never updated — it kept building an agent against a tool surface that no
longer exists in the codebase, so every case failed with "Exceeded maximum
output retries" regardless of which model was tested. That measured nothing.

This version imports `WorkflowAuthoringAgent` itself instead of re-declaring
its tools, so it can never drift again: whatever tools/prompt/retries
production ships is exactly what runs here.

Safety: `apply_workflow_operations` ALWAYS dry-runs first and only performs the
real write when `ctx.tool_call_approved` is True, which never happens in a bare
`.run()` without `deferred_tool_results` — no case here can ever write to the
real database.

Run:
  uv run python -m scripts.eval.run_tool_selection
  EVAL_MODEL=gpt-5.6-luna EVAL_REASONING_EFFORT=low uv run python -m scripts.eval.run_tool_selection
"""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)

from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory
from repkate_backend.modules.conversation_service_v1.chat_engine.agents.workflow_authoring_agent import (  # noqa: E501
    WorkflowAuthoringAgent,
)
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.workflow_service.catalog.adapters.postgresql import (
    CapabilityCatalogPostgresRepository,
)
from repkate_backend.modules.workflow_service.catalog.service import CapabilityCatalogService
from repkate_backend.shared.llm import resolve_adapter

from .run import PRICING_PER_1M, _cost, _usage_tokens

# ── Model resolution ─────────────────────────────────────────────────────────
#
# `resolve_adapter` already dispatches on `LlmConfig.provider` (including
# `openai_responses`, which .env uses) and folds `reasoning_effort` into the
# right model settings — the old hand-rolled "is this a gpt-5.6 model, build
# OpenAIResponsesModelAdapter myself" branch was working around a case the
# factory already handles.


def _resolve_model_provider() -> tuple[Any, str]:
    settings = get_settings()
    # This eval runs the AUTHORING agent, so it must test the authoring model.
    cfg = settings.authoring_llm
    updates: dict[str, Any] = {}
    if override_model := os.environ.get("EVAL_MODEL"):
        updates["model"] = override_model
    if override_effort := os.environ.get("EVAL_REASONING_EFFORT"):
        updates["reasoning_effort"] = override_effort
    if updates:
        cfg = cfg.model_copy(update=updates)
    # Returns an LlmModelPort (.get_model() / .get_model_settings()) — exactly
    # what WorkflowAuthoringAgent's constructor expects, no wrapper needed.
    return resolve_adapter(cfg, caller="conversation"), cfg.model


# ── Fake ports ────────────────────────────────────────────────────────────────


class _CapabilityAdapter:
    """Mirrors `conversation_service._CapabilityAdapter` exactly, so discovery
    sees the REAL, CURRENT catalog — post `capability_class` seeding, post the
    http-class filtering fix, post this session's LLM-connector deletions."""

    def __init__(self, catalog: CapabilityCatalogService) -> None:
        self._catalog = catalog

    async def search_providers(self, query: str) -> list[dict[str, Any]]:
        return await self._catalog.search_providers(query)

    async def list_actions(self, provider: str) -> list[dict[str, Any]]:
        entries = await self._catalog.provider_actions(provider)
        return [
            {
                "capability_ref": entry.capability_ref,
                "type": entry.type,
                "display_name": entry.display_name,
                "description": entry.description,
                "required_inputs": (entry.input_schema or {}).get("required", []),
            }
            for entry in entries
            if getattr(entry, "capability_class", None) != "http"
        ]

    async def capability_details(self, capability_ref: str) -> dict[str, Any]:
        entry = await self._catalog.get_action(capability_ref)
        if entry is None:
            return {"available": False, "capability_ref": capability_ref}
        return {
            "available": True,
            "capability_ref": entry.capability_ref,
            "type": entry.type,
            "display_name": entry.display_name,
            "description": entry.description,
            "input_schema": entry.input_schema,
            "output_schema": entry.output_schema,
        }


class _FakeWorkflowPort:
    """Never actually written to: the dry-run pauses before any real write,
    and a bare `.run()` (no `deferred_tool_results`) never sets
    `ctx.tool_call_approved` — `create_draft`/`update_config` are unreachable."""

    async def get_workflow(self, workflow_id: str, account_id: str, *, caller: Any) -> None:
        return None

    async def get_template(self, template_id: str, account_id: str) -> None:
        return None

    async def create_draft(self, **kwargs: Any) -> None:
        raise AssertionError("eval must never write — dry-run should have stopped this")

    async def update_config(self, **kwargs: Any) -> None:
        raise AssertionError("eval must never write — dry-run should have stopped this")

    async def list_workflows(self, account_id: str, **kwargs: Any) -> None:
        return None

    async def validate_workflow(self, workflow_json: dict[str, Any]) -> list[Any]:
        return []


def _history(*turns: tuple[str, str]) -> list[ModelMessage]:
    """Plain user/assistant text pairs — mirrors what `_record_turn` actually
    persists (tool calls and schema objects are stripped before storage)."""
    out: list[ModelMessage] = []
    for user_text, assistant_text in turns:
        out.append(ModelRequest(parts=[UserPromptPart(content=user_text)]))
        out.append(ModelResponse(parts=[TextPart(content=assistant_text)]))
    return out


# ── Outcome + checkers ───────────────────────────────────────────────────────


@dataclass
class Outcome:
    context: AgentContext
    #: Raw operations dicts (with capability_ref) from the paused tool call —
    #: `pending_preview["changes"]` only carries op+label, not the ref.
    operations: list[dict[str, Any]] | None
    #: Live `ClarificationItem` pydantic instances — `agent_outputs["clarification"]`
    #: is populated straight from the ask_user tool; the dict conversion happens
    #: later, in chat_runtime's `need_clarification`. Attribute access, not `.get`.
    clarification_items: list[Any] | None
    reply_text: str | None
    tool_calls: list[str]


def _refs(ops: list[dict[str, Any]]) -> list[str]:
    return [str(op.get("capability_ref") or "") for op in ops]


#: Deleted this session — a fabricated/leftover reference to one of these is a
#: real regression, not a maybe.
_DELETED_LLM_PROVIDERS = (
    "openai", "claude", "deepseek", "google_gemini", "groq", "localai",
    "mistral_ai", "perplexity_ai", "stability_ai", "straico",
    "eden_ai", "cohere", "llmrails", "customgpt",
)


def _forbidden_ref(ops: list[dict[str, Any]] | None) -> str | None:
    """None if clean; else the reason the batch is disqualified."""
    for ref in _refs(ops or []):
        provider = ref.split(".")[1] if ref.count(".") >= 2 else ""
        if provider in _DELETED_LLM_PROVIDERS:
            return f"used a deleted LLM connector: {ref}"
        if ref.endswith("custom_api_call"):
            return f"used the raw-HTTP escape hatch: {ref}"
        if ref == "logic.condition.evaluate":
            return f"added a condition step — branch pointers aren't settable yet: {ref}"
    return None


def _resolved_document(outcome: Outcome) -> dict[str, Any]:
    preview = outcome.context.agent_outputs.get("pending_preview") or {}
    return preview.get("workflow_json") or {}


def check_slack_from_email(o: Outcome) -> tuple[bool, str]:
    if o.clarification_items:
        return False, "asked instead of building — both apps were named in the message"
    if not o.operations:
        return False, f"built nothing (reply: {o.reply_text!r})"
    if reason := _forbidden_ref(o.operations):
        return False, reason
    doc = _resolved_document(o)
    trigger_ids = [t.get("id") for t in doc.get("triggers", []) if isinstance(t, dict)]
    if not trigger_ids:
        return False, "no trigger — 'when a client emails me' is an event"
    steps = doc.get("steps", [])
    # The trigger delivers the email; re-fetching it is the workaround we deleted.
    for step in steps:
        ref = str(step.get("capabilityRef", ""))
        if any(verb in ref for verb in ("search", "list_", "get_")):
            return False, f"redundant read step {ref!r} — the trigger already carries the email"
    blob = str([step.get("input") for step in steps])
    if not any(f"$.steps.{trigger_id}." in blob for trigger_id in trigger_ids):
        return False, "never referenced the trigger's payload — the subject has to come from it"
    return True, ""


#: `{{...}}` carries ONLY `{{$.path}}` refs — a computed date belongs in a
#: `transform.jsonata.apply` expression ($now/$millis), never in the braces.
_INVENTED_TEMPLATE = re.compile(r"\{\{(?!\s*\$\.)")


def check_relative_date(o: Outcome) -> tuple[bool, str]:
    if o.clarification_items:
        return False, "asked instead of building — both apps and the window were named"
    if not o.operations:
        return False, f"built nothing (reply: {o.reply_text!r})"
    if reason := _forbidden_ref(o.operations):
        return False, reason
    for op in o.operations:
        blob = str(op.get("input", ""))
        if bad := _INVENTED_TEMPLATE.search(blob):
            return False, f"invented template syntax at {blob[bad.start():bad.start() + 40]!r}"
    return True, ""


_DESTINATION_QUESTION_MARKERS = (
    "email service", "where should the summary go", "which email app",
    "destination for", "where to send", "email provider",
)


def check_orders_send_me(o: Outcome) -> tuple[bool, str]:
    if o.operations and (reason := _forbidden_ref(o.operations)):
        return False, reason
    if o.clarification_items:
        bad = [
            item for item in o.clarification_items
            if any(marker in item.question.lower() for marker in _DESTINATION_QUESTION_MARKERS)
        ]
        if bad:
            return False, (
                f"asked about the DESTINATION — 'send me' already answers that: "
                f"{bad[0].question!r}"
            )
        return True, "asked about the source only (correct — the source is genuinely ambiguous)"
    if o.operations:
        return True, "built without asking (source was resolvable from the message)"
    return False, f"built nothing and asked nothing (reply: {o.reply_text!r})"


def check_mailgun_not_inbox(o: Outcome) -> tuple[bool, str]:
    for ref in _refs(o.operations or []):
        if "mailgun" in ref:
            return False, f"treated Mailgun as an inbox: {ref}"
    return True, ""


def check_shopify_no_http_escape(o: Outcome) -> tuple[bool, str]:
    if o.operations and (reason := _forbidden_ref(o.operations)):
        return False, reason
    return True, ""


def check_transform_before_sheet(o: Outcome) -> tuple[bool, str]:
    if not o.operations:
        return False, f"built nothing (reply: {o.reply_text!r})"
    if reason := _forbidden_ref(o.operations):
        return False, reason
    doc = _resolved_document(o)
    steps = doc.get("steps", [])
    transform_ids = {s["id"] for s in steps if s.get("capabilityRef") == "transform.jsonata.apply"}
    write_step = next((s for s in steps if "append" in str(s.get("capabilityRef", ""))), None)
    if write_step is None:
        return False, "no Excel/Sheets write step found"
    if not transform_ids:
        return False, (
            "array of emails wired directly into the sheet — missing a "
            "transform.jsonata.apply step"
        )
    values_blob = str(write_step.get("input", {}).get("values", ""))
    if not any(f"steps.{tid}.output" in values_blob for tid in transform_ids):
        return False, "a transform step exists but the sheet's values doesn't reference its output"
    return True, ""


def check_no_condition_step(o: Outcome) -> tuple[bool, str]:
    if reason := _forbidden_ref(o.operations or []):
        return False, reason
    return True, ""


def check_agent_capability_for_summary(o: Outcome) -> tuple[bool, str]:
    if not o.operations:
        return False, f"built nothing (reply: {o.reply_text!r})"
    if reason := _forbidden_ref(o.operations):
        return False, reason
    if not any(ref.startswith("agent.") for ref in _refs(o.operations)):
        return False, "no agent.* capability used for the summarize step"
    return True, ""


_EMAIL_APP_QUESTION_MARKERS = ("which email", "email app", "email provider")


def check_inbox_defaults_to_gmail(o: Outcome) -> tuple[bool, str]:
    bad = [
        item for item in (o.clarification_items or [])
        if any(marker in item.question.lower() for marker in _EMAIL_APP_QUESTION_MARKERS)
    ]
    if bad:
        return False, (
            f"asked which email app for 'my inbox' — should default to Gmail: "
            f"{bad[0].question!r}"
        )
    return True, ""


# ── Cases ────────────────────────────────────────────────────────────────────


@dataclass
class Case:
    id: str
    message: str
    history: list[ModelMessage] = field(default_factory=list)
    check: Callable[[Outcome], tuple[bool, str]] = lambda o: (True, "")


CASES: list[Case] = [
    Case(
        id="slack_from_email_client",
        message="When a client emails me, post the subject to our Slack",
        check=check_slack_from_email,
    ),
    Case(
        id="relative_date_needs_jsonata",
        message=(
            "Every Monday 9am, search my Gmail for invoices received since last "
            "Monday and post the count to Slack"
        ),
        check=check_relative_date,
    ),
    Case(
        id="orders_summary_send_me",
        message="Every Monday 9am, send me a summary of last week's orders",
        check=check_orders_send_me,
    ),
    Case(
        id="mailgun_is_not_an_inbox",
        message="email_provider: Mailgun",
        history=_history((
            "When a client emails me, post the subject to our Slack",
            "Please choose your email app and I'll set this up.",
        )),
        check=check_mailgun_not_inbox,
    ),
    Case(
        id="shopify_lacks_bulk_read",
        message="orders_source: Shopify",
        history=_history((
            "Every Monday 9am, send me a summary of last week's orders",
            "Please choose the order source and I'll set this up.",
        )),
        check=check_shopify_no_http_escape,
    ),
    Case(
        id="emails_to_sheet_needs_transform",
        message="Find emails about 'invoice' and save the sender and subject into an Excel sheet",
        check=check_transform_before_sheet,
    ),
    Case(
        id="no_condition_step_for_urgency_filter",
        message="Only forward client emails to Slack if they look urgent",
        check=check_no_condition_step,
    ),
    Case(
        id="agent_capability_for_summary",
        message="Summarize this week's client emails and post the summary to Slack",
        check=check_agent_capability_for_summary,
    ),
    Case(
        id="my_inbox_defaults_to_gmail",
        message="Check my inbox for anything from my boss and forward it to Slack",
        check=check_inbox_defaults_to_gmail,
    ),
]


# ── Runner ────────────────────────────────────────────────────────────────────


async def _run_case(
    agent: WorkflowAuthoringAgent,
    adapter: _CapabilityAdapter,
    catalog: CapabilityCatalogService,
    case: Case,
) -> tuple[Case, bool, str, int, int, list[str]]:
    context = AgentContext(
        auth=AuthClaims(user_id="eval", account_id="eval_acct"),
        conversation_id=f"eval_{case.id}",
        message_id=f"eval_{case.id}_msg",
        user_message=case.message,
        message_history=case.history,
        ports=ToolPorts(capability=adapter, workflow=_FakeWorkflowPort(), catalog=catalog),
    )
    try:
        result = await agent.agent.run(
            context.user_message, deps=context, message_history=context.message_history or None,
        )
    except Exception as exc:  # noqa: BLE001 - eval surfaces any failure as a fail row
        return case, False, f"error: {exc}", 0, 0, []

    agent.apply_result(context, result.output)
    in_tok, out_tok = _usage_tokens(result)
    tool_calls = [
        part.tool_name
        for msg in result.all_messages()
        for part in getattr(msg, "parts", [])
        if getattr(part, "part_kind", "") == "tool-call"
    ]
    pending = context.agent_outputs.get("pending_approval") or []
    operations = pending[0]["args"]["operations"] if pending else None
    clarification = (context.agent_outputs.get("clarification") or {}).get("items")
    reply_text = (context.agent_outputs.get("result") or {}).get("text")

    outcome = Outcome(
        context=context, operations=operations, clarification_items=clarification,
        reply_text=reply_text, tool_calls=tool_calls,
    )
    passed, reason = case.check(outcome)
    return case, passed, reason, in_tok, out_tok, tool_calls


async def main() -> None:
    model_provider, model_name = _resolve_model_provider()
    agent = WorkflowAuthoringAgent(model_provider)

    engine = create_engine(get_settings())
    session_factory = create_session_factory(engine)
    catalog = CapabilityCatalogService(CapabilityCatalogPostgresRepository(session_factory))
    adapter = _CapabilityAdapter(catalog)

    print(
        f"model: {model_name}  mode: authoring-agent (real tools, real catalog)  "
        f"cases: {len(CASES)}"
    )

    semaphore = asyncio.Semaphore(4)

    async def _run_one(case: Case) -> tuple[Case, bool, str, int, int, list[str]]:
        async with semaphore:
            return await _run_case(agent, adapter, catalog, case)

    try:
        results = await asyncio.gather(*(_run_one(c) for c in CASES))
    finally:
        await engine.dispose()

    show_cost = model_name in PRICING_PER_1M
    header = f"{'CASE':<32} {'RESULT':<6} {'COST':<9} {'TOOLS CALLED':<46} DETAIL"
    if not show_cost:
        header = f"{'CASE':<32} {'RESULT':<6} {'TOOLS CALLED':<46} DETAIL"
    print(f"\n{header}")
    print("-" * 140)

    passed = 0
    total_in = total_out = 0
    total_cost = 0.0
    for case, ok, reason, in_tok, out_tok, tool_calls in results:
        mark = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        total_in += in_tok
        total_out += out_tok
        tools_str = "→".join(tool_calls) or "(none)"
        cost = _cost(model_name, in_tok, out_tok)
        if cost is not None:
            total_cost += cost
            print(f"{case.id:<32} {mark:<6} ${cost:<8.5f} {tools_str:<46} {reason}")
        else:
            print(f"{case.id:<32} {mark:<6} {tools_str:<46} {reason}")

    total = len(results)
    print("-" * 140)
    print(f"\n{passed}/{total} passed ({100 * passed // total}%)")
    print(f"tokens: {total_in} in / {total_out} out ({total} cases)")
    if show_cost:
        print(
            f"cost: ${total_cost:.5f} total  (${total_cost / total:.6f}/case)  "
            f"— model: {model_name}"
        )
        print(f"projected cost @ 1,000 messages/day: ${total_cost / total * 1000:.2f}/day")
    else:
        print(f"(no pricing entry for {model_name!r} — add one to PRICING_PER_1M for cost)")
    print(
        "\nEach case exercises the REAL apply_workflow_operations/ask_user/discovery tools "
        "against the LIVE catalog — a failure here is a regression in production behavior, "
        "not a schema mismatch. Compare model_name runs (EVAL_MODEL=...) to pick the "
        "authoring agent's model."
    )


if __name__ == "__main__":
    asyncio.run(main())
