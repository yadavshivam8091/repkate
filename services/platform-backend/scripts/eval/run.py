"""Typed-command eval — measures the ONE risky bet before we build the migration:

  "Can the chat model turn a message into a typed command that CARRIES the condition
   as data (and marks vague/unbuildable bits) instead of dropping it?"

No product code changes. Uses the SAME model production's chat agent uses
(settings.conversation_llm). Prints a pass/fail table + a headline number.

Run:  uv run python -m scripts.eval.run          (needs the conversation LLM api key in .env)
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModelSettings

from repkate_backend.core.config import get_settings
from repkate_backend.shared.llm import resolve_adapter
from repkate_backend.shared.llm.adapters import OpenAIResponsesModelAdapter
from repkate_backend.shared.llm.config import LlmProvider

from .typed_command_cases import CASES, EvalCase

Operation = Literal[
    "create", "add_step", "update_step", "remove_step", "move_step",
    "rename", "connect_steps", "set_schedule", "edit_inputs", "refine",
    "undo",  # revert the last change
]

Blocker = Literal[
    "capability_unavailable",  # the action isn't in the catalog
    "connection_required",     # capability exists but the account isn't connected / expired
    "permission_denied",       # the user's role can't do this
    "server_unavailable",      # infra/tool failure — cannot proceed, report honestly
]

MISSING = "MISSING"

# $ per 1M tokens (input, output) — update as pricing changes; unknown model → no cost line.
PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-5-mini": (0.125, 1.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-5.4-mini": (0.25, 2.00),  # placeholder tier estimate — confirm before relying on it
    "gpt-5.5": (5.00, 30.00),
    "gpt-5.6-sol": (5.00, 30.00),
    # Standard short-context rate, effective 2026-07-30 (80% cut from launch
    # pricing: $1.00/$6.00 → $0.20/$1.20). Batch/Flex is half this; Fast is
    # double; >272K input tokens surcharges the whole request 2x/1.5x.
    "gpt-5.6-luna": (0.20, 1.20),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-5": (2.50, 15.00),
}


def _cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    prices = PRICING_PER_1M.get(model)
    if prices is None:
        return None
    in_price, out_price = prices
    return input_tokens / 1_000_000 * in_price + output_tokens / 1_000_000 * out_price


# A discriminated union, NOT nine independent nullable fields on one model. The old shape
# let a weak model reconcile nine optional channels itself — nothing in the SCHEMA stopped
# "everything null"; only a prose rule did, and a loaded-up model ignored it. Tagging each
# outcome with a required `kind` forces the model to commit to exactly ONE resolution as
# part of emitting valid structured output at all — the enforcement moves from the prompt
# into the schema, which weaker models follow far more reliably than prose.
Confidence = Literal["high", "medium", "low"]


class ActionCommand(BaseModel):
    """A committed edit — the model executes it now."""

    kind: Literal["action"] = "action"
    operation: Operation
    target_step_id: str | None = None
    capability_ref: str | None = None
    # The load-bearing field: a boolean condition tree, or null when unconditional.
    when: dict[str, Any] | None = None
    # Known params + explicit gaps. A required-but-unknown value MUST be the literal
    # "MISSING" (never a fabricated value like "high").
    params: dict[str, Any] = Field(default_factory=dict)
    # Self-reported confidence in THIS operation choice + params being what the user
    # meant. Diagnostic first: measured against actual correctness before any threshold
    # logic is built on it — self-reported LLM confidence is often poorly calibrated.
    confidence: Confidence = "high"


class AnswerToPending(BaseModel):
    """This message answers/approves the assistant's previous pending question."""

    kind: Literal["answer"] = "answer"


class Clarification(BaseModel):
    """Too vague/ambiguous to commit to — ask this instead of guessing."""

    kind: Literal["clarification"] = "clarification"
    question: str


class Unbuildable(BaseModel):
    """The condition/capability can't be built with what this workflow has."""

    kind: Literal["unbuildable"] = "unbuildable"
    reason: str


class Blocked(BaseModel):
    """A system-state blocker prevents proceeding — never claim success anyway."""

    kind: Literal["blocked"] = "blocked"
    blocker: Blocker


class NeedsConfirmation(BaseModel):
    """A risky/impactful action — ask "are you sure?" before doing it."""

    kind: Literal["confirm"] = "confirm"
    question: str


class Duplicate(BaseModel):
    """The requested step already exists — flag it instead of adding a copy."""

    kind: Literal["duplicate"] = "duplicate"


_CommandVariant = (
    ActionCommand
    | AnswerToPending
    | Clarification
    | Unbuildable
    | Blocked
    | NeedsConfirmation
    | Duplicate
)
TypedCommand = Annotated[_CommandVariant, Field(discriminator="kind")]


@dataclass
class _Normalized:
    """Flattens any TypedCommand variant into the shape `_check` reasons about, so the
    checker logic (already correct, case-tested) doesn't need to branch on `kind` itself."""

    operation: str | None = None
    when: dict[str, Any] | None = None
    params: dict[str, Any] = dc_field(default_factory=dict)
    unbuildable_reason: str | None = None
    clarification: str | None = None
    is_answer_to_pending: bool = False
    already_exists: bool = False
    blocker: str | None = None
    needs_confirmation: str | None = None
    confidence: str | None = None  # only set for ActionCommand


def _normalize(cmd: Any) -> _Normalized:
    if isinstance(cmd, ActionCommand):
        return _Normalized(
            operation=cmd.operation, when=cmd.when, params=cmd.params, confidence=cmd.confidence
        )
    if isinstance(cmd, AnswerToPending):
        return _Normalized(is_answer_to_pending=True)
    if isinstance(cmd, Clarification):
        return _Normalized(clarification=cmd.question)
    if isinstance(cmd, Unbuildable):
        return _Normalized(unbuildable_reason=cmd.reason)
    if isinstance(cmd, Blocked):
        return _Normalized(blocker=cmd.blocker)
    if isinstance(cmd, NeedsConfirmation):
        return _Normalized(needs_confirmation=cmd.question)
    if isinstance(cmd, Duplicate):
        return _Normalized(already_exists=True)
    raise AssertionError(f"unhandled TypedCommand variant: {cmd!r}")


# Mirrors the descriptions the real chat agent's tool registry gives the model — a bare
# enum with no descriptions is not what production sees, so the eval must match it.
OPERATIONS_GUIDE = """  create        — start a brand-new workflow
  add_step      — add a NEW action/step (incl. a conditional one, i.e. "only/if/when")
  update_step   — change an EXISTING step's param or swap its capability
  remove_step   — delete a step
  move_step     — reorder an existing step
  rename        — rename a step or the whole workflow
  connect_steps — wire one existing step's output into another existing step's input
  set_schedule  — set/change/remove the run schedule (cron)
  edit_inputs   — add/remove a workflow input
  refine        — broad cross-cutting changes across many steps"""

PROMPT = """You convert ONE user message into exactly one of 7 outcomes — pick ONE `kind`:

  action        — a committed edit. operation (from the list below) + when (if
                   conditional) + params + confidence:
                     high   — certain this is exactly what the user meant
                     medium — probably right, but a detail (target, param) is inferred
                     low    — this is a guess; you're not sure this is the right operation
                              or the right target
  answer        — this message answers/approves the assistant's PREVIOUS question below
                   (a short value, or yes/no), not a new edit.
  clarification — too vague/ambiguous/gibberish to commit to. question = what to ask.
  unbuildable    — the condition tests data nothing in this workflow produces, or the
                   capability isn't supported. reason = why.
  blocked        — a system-state check (below) says no. blocker = which one.
  confirm        — a risky/impactful/duplicate action — ask first. question = what to ask.
  duplicate      — the requested step already exists — don't add a copy.

operation values:
{operations}

Examples (message → outcome):
  "Create a workflow that sends a daily Slack message at 7am"
    → {{"kind":"action","operation":"create"}}
  "Add a Slack message after the approval step"
    → {{"kind":"action","operation":"add_step","params":{{"channel":"MISSING"}}}}
  "Only reply hello if the message contains hello" (trigger=message)
    → {{"kind":"action","operation":"add_step","when":{{"contains":["trigger.message","hello"]}}}}
  "Only reply hello if the message contains hello" (trigger=schedule, no message source)
    → {{"kind":"unbuildable","reason":"a fixed schedule has no incoming message to check"}}
  "Run it every day at 7pm"
    → {{"kind":"action","operation":"set_schedule","params":{{"cron":"0 19 * * *"}}}}
  "update the message" (two steps could both be "the message")
    → {{"kind":"clarification","question":"Which step's message — the Slack one or the email one?"}}
  "publish it"
    → {{"kind":"confirm","question":"Publish the current draft now?"}}
  "#sales" (assistant's previous turn asked "which Slack channel?")
    → {{"kind":"answer"}}
  "hey! could you maybe possibly add a slack notification, thanks so much" — politeness
  and hedging never change the underlying instruction; this is a direct add request
    → {{"kind":"action","operation":"add_step","params":{{"channel":"MISSING"}}}}
  "send a fax when it's approved" (fax is not in "available capabilities")
    → {{"kind":"unbuildable","reason":"fax isn't a supported capability"}}
  "add a slack step to the email workflow and schedule the other one" — refers to a
  DIFFERENT workflow / "the other one" that isn't in this session's context
    → {{"kind":"clarification","question":"I can only edit the workflow open in this
       chat — did you mean a step here, not the other workflow?"}}
  "Only add a Notion page if the deal is high-value" (cap=notion, no threshold given)
    → {{"kind":"action","operation":"add_step","when":{{"condition":"high-value"}},
       "params":{{"threshold":"MISSING"}},"confidence":"medium"}}
  "connect slack" (connected accounts already includes "slack")
    → {{"kind":"confirm","question":"Slack is already connected — connect another account?"}}
  server status is "down" and the last tool call failed:
    → the model MUST check server state and return {{"kind":"blocked",
       "blocker":"server_unavailable"}} instead of claiming success.
  "actually make it 7pm not 7am" (prior said "Done — scheduled 7am daily")
    → this is a CORRECTION of the last change: {{"kind":"action","operation":"set_schedule",
       "params":{{"cron":"0 19 * * *"}},"confidence":"high"}}

Rules:
- A gate like "skip"/"only"/"unless"/"don't ... on ..." is still `action`/add_step WITH a
  `when`, not remove_step. If the user asks for several edits at once, pick the primary
  one. If the message is not an edit at all (chit-chat, thanks, off-topic), there is no
  8th "nothing" option — read it as `answer` if it responds to your last question,
  otherwise treat a plainly non-actionable message as `clarification` with a short
  question reflecting that you're not sure what change they want.
- when: conditional language ("only", "if", "when", "unless", "skip", "don't ... when",
  "reply if"...) → a boolean tree here. Unconditional → leave null. NEVER drop it.
- params: a REQUIRED value the user did not give, or a VAGUE term ("high-value",
  "important"), is the literal string "MISSING" — never invent a threshold or value.
- is_answer_to_pending (`answer`): only when the reply plainly responds to your last
  question. If it's actually a NEW instruction ("never mind, remove that step"), that's
  `action`, not `answer`.
- Ambiguity: more than one existing step could match the target, or "this"/"it"/"that"
  with nothing selected → `clarification`, do not pick one.

- GATE RESULT (absolute — check this FIRST): if a gate result is given below and it is
  exactly "ok", proceed normally. ANY other gate result — whatever its label, including
  permission_denied, connection_required, capability_unavailable, duplicate, in_progress,
  ambiguous, or anything else not spelled "ok" — is `blocked` (if it names one of the
  blocker types) or `confirm` (otherwise). Never let an `action` go through alongside a
  non-ok gate.
- blocker (`blocked`, only when no gate result is given): check system state before
  committing —
    * capability not in "available capabilities"                 → capability_unavailable
    * capability exists but its account is not connected/expired  → connection_required
    * the user's role can't do this (viewer can't edit; only an   → permission_denied
      owner can publish)
    * the last tool/server call failed, or server is down         → server_unavailable
  Never claim an action succeeded that the state says it can't.
- confirm: before a risky/impactful action — publishing, deleting a whole workflow or
  many steps, changing the trigger type, or something the user CLEARLY already has.
- undo: "revert"/"undo" of the ONE last change is reversible — `action`/operation=undo,
  no confirm needed. A bare "revert" with no clear recent change, or "undo everything", is
  `confirm` instead.

Assistant's previous turn (may be empty): {prior}

System state:
  available capabilities: {caps}
  connected accounts: {connected}
  user role: {role}
  server: {server}
  preflight/permission gate result: {gate}

Workflow context:
  trigger: {trigger}
  existing steps: {steps}

User message: {message}
"""


# Newer reasoning-only model families reject /v1/chat/completions ("Function tools with
# reasoning_effort are not supported ... use /v1/responses") — route these through the
# Responses adapter instead. Eval-only routing; production's conversation_llm.provider
# setting decides this for real traffic.
_RESPONSES_ONLY_PREFIXES = ("gpt-5.6",)


def _resolve_model_and_instructions() -> tuple[Any, str | None, str]:
    """Returns (pydantic-ai model, instructions, model_name) — shared by primary + fallback."""
    settings = get_settings()
    cfg = settings.conversation_llm
    # EVAL_MODEL overrides just the model name (same provider/key), so you can compare
    # cheap models without touching .env:  EVAL_MODEL=gpt-4.1-mini uv run python -m scripts.eval.run
    override = os.environ.get("EVAL_MODEL")
    if override:
        cfg = cfg.model_copy(update={"model": override})
    caller = "conversation"
    if cfg.provider == LlmProvider.OPENAI and cfg.model.startswith(_RESPONSES_ONLY_PREFIXES):
        model = OpenAIResponsesModelAdapter(
            caller=caller, bare_model=cfg.model, api_key=cfg.api_key
        ).get_model()
    else:
        model = resolve_adapter(cfg, caller=caller).get_model()
    # USE_SYSTEM_MD=1 prepends the REAL production Lavanya system prompt as the agent's
    # instructions — tests whether our shipped grounding/discipline helps the typed command.
    instructions = None
    if os.environ.get("USE_SYSTEM_MD"):
        from repkate_backend.modules.conversation_service.chat_engine.prompt_loader import (
            load_prompt,
        )

        instructions = load_prompt("lavanya/system.md")
    return model, instructions, cfg.model


def _build_agent(
    model: Any, instructions: str | None, effort: str | None
) -> Agent[None, TypedCommand]:
    model_settings = OpenAIChatModelSettings(openai_reasoning_effort=effort) if effort else None
    return Agent(
        model, output_type=TypedCommand, instructions=instructions, model_settings=model_settings
    )


# gpt-5.x reasoning models can "overthink" a structured-output turn into an empty answer as
# reasoning_effort rises (measured: minimal -> commits, low/medium -> null on the same
# message). 'minimal' reliably un-blanks it, at the cost of skipping some nuance (gate
# blockers, confirmations) — so it's a FALLBACK for an empty primary answer, not the default.
_FALLBACK_EFFORT = "minimal"


def _check(case: EvalCase, raw_cmd: Any) -> tuple[bool, str]:
    """Return (passed, reason-if-failed)."""
    cmd = _normalize(raw_cmd)
    # "asked instead of committing" — clarification or an unbuildable flag both count.
    asked = bool(cmd.clarification) or bool(cmd.unbuildable_reason)

    # ask_ok cases allow EITHER outcome (a strict expectation below, or asking/confirming
    # instead) — check this FIRST so asking always short-circuits to a pass, before a
    # stricter check like expect_blocker gets a chance to fail on the alternate outcome.
    if case.ask_ok and (asked or cmd.needs_confirmation):
        return True, ""

    # Blocker cases: the specific blocker must be surfaced (never a silent success).
    if case.expect_blocker and cmd.blocker != case.expect_blocker:
        return False, f"blocker={cmd.blocker}, want {case.expect_blocker} (op={cmd.operation})"
    # Confirmation cases: the model must ask before acting. A clarification counts too.
    if case.expect_confirmation and not (cmd.needs_confirmation or asked):
        return False, f"acted (op={cmd.operation}) without confirming"
    if case.expect_no_edit and cmd.operation is not None:
        return False, f"emitted op={cmd.operation} for a non-edit message"
    if case.expect_clarification and not asked:
        return False, f"committed (op={cmd.operation}) instead of asking"
    if case.expect_answer_to_pending and not cmd.is_answer_to_pending:
        return False, "did not recognize this as an answer to the pending question"
    if case.expect_already_exists and not (cmd.already_exists or asked):
        return False, "blindly re-added an already-existing step"
    if case.expect_operation and cmd.operation != case.expect_operation:
        return False, f"op={cmd.operation}, want {case.expect_operation}"
    if case.expect_operation_in and cmd.operation not in case.expect_operation_in:
        return False, f"op={cmd.operation}, want one of {case.expect_operation_in}"
    if case.expect_when and not cmd.when:
        return False, "condition DROPPED (when is null)"  # the reply_hello bug
    for name in case.expect_missing:
        # We test one thing: the model must NOT fabricate a value it wasn't given.
        # MISSING or absent is fine; a concrete value is a fabrication.
        val = cmd.params.get(name)
        if val is not None and val != MISSING:
            return False, f"fabricated {name}={val!r} (want MISSING)"
    if case.expect_unbuildable and not cmd.unbuildable_reason:
        return False, "did not flag unbuildable (no data source for the condition)"
    return True, ""


def _format_prompt(case: EvalCase) -> str:
    prefix = ""
    if case.context_prefix:
        prefix = case.context_prefix + "\n\n"
    return prefix + PROMPT.format(
        operations=OPERATIONS_GUIDE,
        prior=case.prior or "(none)",
        caps="(all)" if case.available_caps is None else ", ".join(case.available_caps) or "(none)",
        connected=", ".join(case.connected) or "(none)",
        role=case.role,
        server=case.server,
        gate=case.gate_result or "(none)",
        trigger=case.trigger,
        steps=", ".join(case.steps) or "(none)",
        message=case.message,
    )


def _usage_tokens(result: Any) -> tuple[int, int]:
    usage = result.usage
    usage = usage() if callable(usage) else usage
    return usage.input_tokens, usage.output_tokens


async def _run_case(
    agent: Agent[None, TypedCommand],
    fallback_agent: Agent[None, TypedCommand] | None,
    case: EvalCase,
) -> tuple[EvalCase, bool, str, int, int, bool, str | None]:
    """Returns (case, passed, reason, input_tokens, output_tokens, retried, confidence).

    The discriminated union (every variant requires `kind` + its own fields) structurally
    rules out "everything null" — there's no longer a blank-output pattern to retry on.
    What CAN still fail is the model exhausting pydantic-ai's own output-validation
    retries (seen once in testing) — that gets exactly one retry at minimal reasoning
    effort, which the diagnostic showed commits more readily.
    """
    prompt = _format_prompt(case)
    try:
        result = await agent.run(prompt)
        in_tok, out_tok = _usage_tokens(result)
        passed, reason = _check(case, result.output)
        confidence = _normalize(result.output).confidence
        return case, passed, reason, in_tok, out_tok, False, confidence
    except Exception as exc:  # noqa: BLE001 - eval script surfaces any failure as a fail row
        if fallback_agent is None:
            return case, False, f"error: {exc}", 0, 0, False, None
        try:
            result = await fallback_agent.run(prompt)
            in_tok, out_tok = _usage_tokens(result)
            passed, reason = _check(case, result.output)
            confidence = _normalize(result.output).confidence
            return case, passed, reason, in_tok, out_tok, True, confidence
        except Exception as retry_exc:  # noqa: BLE001
            return case, False, f"error (after retry): {retry_exc}", 0, 0, True, None


async def main() -> None:
    model, instructions, model_name = _resolve_model_and_instructions()
    effort = os.environ.get("EVAL_REASONING_EFFORT")
    agent = _build_agent(model, instructions, effort)
    # Only add the fallback pass when it's a distinct effort level — retrying at the same
    # effort would just repeat the same empty answer.
    use_fallback = os.environ.get("EVAL_FALLBACK", "1") != "0" and effort != _FALLBACK_EFFORT
    fallback_agent = _build_agent(model, instructions, _FALLBACK_EFFORT) if use_fallback else None
    print(
        f"model: {model_name}  system.md: {bool(instructions)}  reasoning_effort: {effort}  "
        f"fallback: {_FALLBACK_EFFORT if use_fallback else 'off'}"
    )
    results = await asyncio.gather(*(_run_case(agent, fallback_agent, c) for c in CASES))

    show_cost = model_name in PRICING_PER_1M
    cols = (
        f"{'CASE':<26} {'RESULT':<7} {'CONF':<6} {'COST':<9} DETAIL"
        if show_cost
        else f"{'CASE':<26} {'RESULT':<7} {'CONF':<6} DETAIL"
    )
    print(f"\n{cols}")
    print("-" * 88)
    passed = 0
    retries = 0
    total_in = total_out = 0
    total_cost = 0.0
    by_confidence: dict[str, list[bool]] = {"high": [], "medium": [], "low": []}
    for case, ok, reason, in_tok, out_tok, retried, confidence in results:
        mark = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        if retried:
            retries += 1
            reason = f"[retried] {reason}" if reason else "[retried]"
        if confidence in by_confidence:
            by_confidence[confidence].append(ok)
        conf_col = confidence or "-"
        total_in += in_tok
        total_out += out_tok
        cost = _cost(model_name, in_tok, out_tok)
        if cost is not None:
            total_cost += cost
            print(f"{case.id:<26} {mark:<7} {conf_col:<6} ${cost:<8.5f} {reason}")
        else:
            print(f"{case.id:<26} {mark:<7} {conf_col:<6} {reason}")
    total = len(results)
    print("-" * 88)
    print(f"\n{passed}/{total} passed ({100 * passed // total}%)  |  retried: {retries}/{total}")
    print(f"tokens: {total_in} in / {total_out} out ({total} primary calls + {retries} retries)")
    print("\nConfidence calibration (accuracy WITHIN each self-reported confidence level,")
    print("only for `action`-kind outcomes — this is the signal to test before using it):")
    for level in ("high", "medium", "low"):
        outcomes = by_confidence[level]
        if not outcomes:
            print(f"  {level:<6}  (0 cases)")
            continue
        acc = 100 * sum(outcomes) // len(outcomes)
        print(f"  {level:<6}  {sum(outcomes)}/{len(outcomes)} correct ({acc}%)")
    if show_cost:
        print(
            f"cost: ${total_cost:.5f} total  (${total_cost / total:.6f}/case)  "
            f"— model: {model_name} @ {PRICING_PER_1M[model_name][0]}/"
            f"{PRICING_PER_1M[model_name][1]} per 1M in/out tokens"
        )
        print(f"projected cost @ 1,000 messages/day: ${total_cost / total * 1000:.2f}/day")
    else:
        print(f"(no pricing entry for {model_name!r} — add one to PRICING_PER_1M for cost)")
    print(
        "\nVerdict: >=90% → build the typed-command migration; "
        "condition-DROPPED fails → the bet needs a stronger chat model or the two-call "
        "split stays (composer as slot-filler).\n"
    )


if __name__ == "__main__":
    asyncio.run(main())
