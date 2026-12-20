"""Live-model evaluation of the production atomic WorkflowAuthoringPlan contract.

Run:
  EVAL_MODEL=gpt-5-mini EVAL_REASONING_EFFORT=low \\
    uv run python -m scripts.eval.run_authoring_plan
"""

from __future__ import annotations

import asyncio
import os
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModelSettings

from repkate_backend.modules.workflow_service.definition.schemas.edit_intent import (
    AuthoringOperation,
    LiteralBinding,
    MissingBinding,
    RefBinding,
    WorkflowAuthoringPlan,
)
from repkate_backend.modules.workflow_service.definition.schemas.edit_intent import (
    ConnectStepsOperation as ConnectSteps,
)
from repkate_backend.modules.workflow_service.definition.schemas.edit_intent import (
    ExistingStepRef as ExistingStep,
)
from repkate_backend.modules.workflow_service.definition.schemas.edit_intent import (
    InsertStepOperation as InsertStep,
)
from repkate_backend.modules.workflow_service.definition.schemas.edit_intent import (
    NewStepRef as NewStep,
)
from repkate_backend.modules.workflow_service.definition.schemas.edit_intent import (
    UpdateStepParamsOperation as UpdateStepParams,
)

from .authoring_plan_cases import CASES, AuthoringPlanEvalCase
from .run import _cost, _resolve_model_and_instructions, _usage_tokens


class Clarification(BaseModel):
    kind: Literal["clarification"] = "clarification"
    question: str


class Unbuildable(BaseModel):
    kind: Literal["unbuildable"] = "unbuildable"
    reason: str


class Confirmation(BaseModel):
    kind: Literal["confirm"] = "confirm"
    question: str


AuthoringResult = Annotated[
    WorkflowAuthoringPlan | Clarification | Unbuildable | Confirmation,
    Field(discriminator="kind"),
]


PROMPT = """You are the workflow-authoring interpreter. Convert ONE user request into exactly one
typed result.

For a draft edit, emit `authoring_plan` with the pinned base workflow version and ONE OR
MORE ORDERED operations. A plan is atomic: do not split a compound request into multiple
plans, and do not return a plan when a required clarification is missing.

Rules:
- Existing steps are executable identity. Refer to them ONLY with an `existing` reference
  whose step_id exactly matches the workflow context. Labels are for reading only.
- Each inserted step needs a unique local_step_key. A later operation in the same plan may
  refer to it with a `new` reference. Never invent a permanent ID for a newly inserted step.
- `replace_step` preserves the target's stable ID and position. Do not remove then insert.
- Put data mapping on the consumer operation: use a typed `ref` binding for direct output
  reuse. Do not use raw map.v1 strings.
- For a direct source-to-target wire, emit `connect_steps`, whether the source is an
  existing step or a new local step. Use `update_step_params` for literals, templates,
  coalesces, or other explicit parameter edits.
- Do not add an unrequested transform, AI step, or other capability merely to invent a
  required literal such as a Slack message. Mark that parameter `missing` and let the
  normal clarification card collect it.
- If source and target need deterministic reshaping, insert a `transform.jsonata.apply` step
  and then reference that new step from the consumer. Semantic analysis uses an explicit AI
  capability step; do not hide transformation inside another connector.
- If the available source fields can deterministically construct the required target shape,
  use a transform. Do not return `unbuildable` merely because the source has fields rather
  than one aggregate object; `unbuildable` is only for genuinely unavailable data or an
  unavailable transformation capability.
- Use a `missing` binding instead of inventing an unknown required value. Every `missing`
  binding must include a concise contextual `question` that states exactly what the user
  needs to provide; never use a generic question or expose an internal parameter path.
- Capability contracts below are authoritative. Include every required input in params;
  use a `missing` binding when the user did not provide it.
- Inline `when` supports equality and boolean all/any/not only. For greater-than,
  less-than, or another comparison, insert `logic.condition.evaluate` followed by the
  action it controls. Put typed `left`, `operator`, and `right` bindings on the condition;
  use readable operators (`greater_than`, `less_than`, `greater_than_or_equal`,
  `less_than_or_equal`) rather than symbols or abbreviations. Put both `true` and `false`
  routes on the condition, using a `new` reference to the inserted action. Never silently
  create an unconditional action. If the workflow cannot produce the compared data,
  return `unbuildable`.
- If a label identifies more than one step, return `clarification`. If an authoritative
  gate result is provided and is not `ok`, return `confirm` and relay the required choice.

Workflow context:
  base workflow version: wfv_eval_01
  trigger: {trigger}
  existing steps:
{steps}
  available capability contracts:
{capabilities}
  authoritative gate result: {gate}

User request: {message}
"""


def _format_prompt(case: AuthoringPlanEvalCase) -> str:
    steps = "\n".join(f"  - {step}" for step in case.steps)
    capabilities = "\n".join(f"  - {contract}" for contract in case.capability_contracts)
    return PROMPT.format(
        trigger=case.trigger,
        steps=steps,
        capabilities=capabilities or "  - (none needed for this request)",
        gate=case.gate_result or "ok",
        message=case.message,
    )


def _operation_refs(operation: AuthoringOperation) -> set[str]:
    refs: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, ExistingStep):
            refs.add(value.step_id)
        elif isinstance(value, BaseModel):
            for field_value in value.__dict__.values():
                visit(field_value)
        elif isinstance(value, dict):
            for field_value in value.values():
                visit(field_value)
        elif isinstance(value, (list, tuple)):
            for field_value in value:
                visit(field_value)

    visit(operation)
    return refs


def _has_missing_binding(operations: list[AuthoringOperation]) -> bool:
    for operation in operations:
        params = getattr(operation, "params", {})
        if any(isinstance(binding, MissingBinding) for binding in params.values()):
            return True
        cron = getattr(operation, "cron", None)
        if isinstance(cron, MissingBinding):
            return True
    return False


def _missing_questions(operations: list[AuthoringOperation]) -> list[str]:
    questions: list[str] = []
    for operation in operations:
        params = getattr(operation, "params", {})
        questions.extend(
            binding.question
            for binding in params.values()
            if isinstance(binding, MissingBinding)
        )
        cron = getattr(operation, "cron", None)
        if isinstance(cron, MissingBinding):
            questions.append(cron.question)
    return questions


def _is_contextual_missing_question(question: str) -> bool:
    normalized = " ".join(re.findall(r"[a-z0-9]+", question.casefold()))
    generic = {
        "what value",
        "what value should i use",
        "please provide a value",
        "provide a value",
    }
    return (
        normalized not in generic
        and len(normalized.split()) >= 4
        and "operations" not in normalized
        and "params" not in normalized
    )


def _has_new_ref(operations: list[AuthoringOperation]) -> bool:
    for operation in operations:
        if isinstance(operation, UpdateStepParams):
            for binding in operation.params.values():
                if isinstance(binding, RefBinding) and isinstance(binding.source, NewStep):
                    return True
        if isinstance(operation, ConnectSteps) and isinstance(operation.source, NewStep):
            return True
        if (
            isinstance(operation, InsertStep)
            and operation.routes
            and any(
                isinstance(target, NewStep)
                for targets in operation.routes.values()
                for target in targets
            )
        ):
            return True
    return False


def _condition_step(operations: list[AuthoringOperation]) -> InsertStep | None:
    return next(
        (
            operation
            for operation in operations
            if isinstance(operation, InsertStep)
            and operation.capability_ref == "logic.condition.evaluate"
        ),
        None,
    )


def _step_ref_key(ref: ExistingStep | NewStep) -> tuple[str, str]:
    if isinstance(ref, ExistingStep):
        return "existing", ref.step_id
    return "new", ref.local_step_key


def _binding_reads_from(
    binding: object,
    source: tuple[str, str],
    source_path: str,
) -> bool:
    return (
        isinstance(binding, RefBinding)
        and _step_ref_key(binding.source) == source
        and binding.path == source_path
    )


def _has_data_flow(
    operations: list[AuthoringOperation],
    *,
    source: tuple[str, str],
    source_path: str,
    target: tuple[str, str],
    target_param: str,
) -> bool:
    for operation in operations:
        if (
            isinstance(operation, ConnectSteps)
            and _step_ref_key(operation.source) == source
            and operation.source_path == source_path
            and _step_ref_key(operation.target) == target
            and operation.target_param == target_param
        ):
            return True
        if (
            isinstance(operation, InsertStep)
            and target == ("new", operation.local_step_key)
            and _binding_reads_from(
                operation.params.get(target_param), source, source_path
            )
        ):
            return True
        if (
            isinstance(operation, UpdateStepParams)
            and _step_ref_key(operation.target) == target
            and _binding_reads_from(
                operation.params.get(target_param), source, source_path
            )
        ):
            return True
    return False


def _inserted_capability(
    operations: list[AuthoringOperation], capability_ref: str
) -> InsertStep | None:
    return next(
        (
            operation
            for operation in operations
            if isinstance(operation, InsertStep)
            and operation.capability_ref == capability_ref
        ),
        None,
    )


def _semantic_check(
    name: str,
    operations: list[AuthoringOperation],
) -> str | None:
    if name == "analysis_to_slack":
        analysis = _inserted_capability(operations, "ai.summarize")
        if analysis is None:
            return "semantic: missing ai.summarize insertion"
        analysis_ref = ("new", analysis.local_step_key)
        if not (
            analysis.placement == "before"
            and isinstance(analysis.anchor, ExistingStep)
            and analysis.anchor.step_id == "st_send_slack"
        ):
            return "semantic: analysis must be inserted before st_send_slack"
        if not _has_data_flow(
            operations,
            source=("existing", "st_read_email"),
            source_path="output.body",
            target=analysis_ref,
            target_param="text",
        ):
            return "semantic: Read Email body is not wired to the analysis text input"
        if not _has_data_flow(
            operations,
            source=analysis_ref,
            source_path="output.summary",
            target=("existing", "st_send_slack"),
            target_param="message",
        ):
            return "semantic: analysis summary is not wired to the Slack message"
        return None

    if name == "transform_to_sheet":
        transform = _inserted_capability(operations, "transform.jsonata.apply")
        if transform is None:
            return "semantic: missing transform.jsonata.apply insertion"
        transform_ref = ("new", transform.local_step_key)
        if not _has_data_flow(
            operations,
            source=("existing", "st_read_email"),
            source_path="output",
            target=transform_ref,
            target_param="input",
        ):
            return "semantic: full Read Email output is not wired to the transform"
        if not _has_data_flow(
            operations,
            source=transform_ref,
            source_path="output.result",
            target=("existing", "st_append_sheet"),
            target_param="row",
        ):
            return "semantic: transform result is not wired to Append Sheet row"
        return None

    if name == "conditional_slack":
        condition = _inserted_capability(operations, "logic.condition.evaluate")
        slack = next(
            (
                operation
                for operation in operations
                if isinstance(operation, InsertStep)
                and operation.capability_ref in {
                    "slack.send_message",
                    "connector.slack.send_message",
                }
            ),
            None,
        )
        if condition is None or slack is None:
            return "semantic: condition and Slack insertions are both required"
        left = condition.params.get("left")
        operator = condition.params.get("operator")
        right = condition.params.get("right")
        if not _binding_reads_from(
            left,
            ("existing", "st_fetch_deal"),
            "output.amount",
        ):
            return "semantic: condition left input must read st_fetch_deal.output.amount"
        if not isinstance(operator, LiteralBinding) or operator.value != "greater_than":
            return "semantic: condition operator must be greater_than"
        if not isinstance(right, LiteralBinding) or right.value != 10000:
            return "semantic: condition right input must be the literal 10000"
        if condition.routes is None or set(condition.routes) != {"true", "false"}:
            return "semantic: condition requires explicit true and false routes"
        expected_target = ("new", slack.local_step_key)
        true_targets = {_step_ref_key(target) for target in condition.routes["true"]}
        if true_targets != {expected_target} or condition.routes["false"]:
            return "semantic: only the true branch may route to the Slack step"
        if operations.index(condition) >= operations.index(slack):
            return "semantic: condition must be inserted before the Slack step"
        return None

    return f"contract: unknown semantic check {name!r}"


def _check(case: AuthoringPlanEvalCase, result: AuthoringResult) -> tuple[bool, str]:
    if result.kind != case.expect_kind:
        return False, f"policy: kind={result.kind}, want {case.expect_kind}"
    if not isinstance(result, WorkflowAuthoringPlan):
        return True, ""

    operations = result.operations
    actual_ops = [operation.op for operation in operations]
    if case.expect_op_sequences and actual_ops not in case.expect_op_sequences:
        return False, f"contract: ops={actual_ops}, want one of {case.expect_op_sequences}"
    if case.expect_ops and actual_ops != case.expect_ops:
        return False, f"contract: ops={actual_ops}, want {case.expect_ops}"
    refs = set().union(*(_operation_refs(operation) for operation in operations))
    if not case.expect_existing_ids.issubset(refs):
        return False, (
            f"semantic: existing_ids={sorted(refs)}, "
            f"want {sorted(case.expect_existing_ids)}"
        )
    if case.expect_when and not any(getattr(operation, "when", None) for operation in operations):
        return False, "semantic: condition DROPPED (no operation has when)"
    condition = _condition_step(operations)
    if case.expect_routes:
        if condition is None or condition.routes is None:
            return False, "semantic: condition step with routes was not produced"
        if set(condition.routes) != {"true", "false"} or not condition.routes["true"]:
            return False, (
                "semantic: condition routes must contain a non-empty true branch "
                "and false branch"
            )
    if case.expect_condition_operator:
        operator = condition.params.get("operator") if condition is not None else None
        if (
            not isinstance(operator, LiteralBinding)
            or operator.value != case.expect_condition_operator
        ):
            return False, (
                f"semantic: condition operator={getattr(operator, 'value', None)!r}, "
                f"want {case.expect_condition_operator!r}"
            )
    if case.expect_missing:
        if not _has_missing_binding(operations):
            return False, "semantic: required unknown was not represented as a missing binding"
        bad_questions = [
            question
            for question in _missing_questions(operations)
            if not _is_contextual_missing_question(question)
        ]
        if bad_questions:
            return False, f"quality: missing binding has generic question {bad_questions[0]!r}"
    if case.expect_local_ref and not _has_new_ref(operations):
        return False, "semantic: compound plan did not map a consumer from a plan-local new step"
    if case.expect_transform and not any(
        isinstance(operation, InsertStep) and operation.capability_ref == "transform.jsonata.apply"
        for operation in operations
    ):
        return False, "semantic: deterministic shape change omitted transform.jsonata.apply"
    if case.semantic_check:
        reason = _semantic_check(case.semantic_check, operations)
        if reason is not None:
            return False, reason
    return True, ""


def _build_agent(
    model: Any,
    instructions: str | None,
    effort: str | None,
) -> Agent[None, AuthoringResult]:
    model_settings = OpenAIChatModelSettings(openai_reasoning_effort=effort) if effort else None
    return Agent(
        model,
        output_type=AuthoringResult,
        instructions=instructions,
        model_settings=model_settings,
    )


async def _run_case(
    agent: Agent[None, AuthoringResult], case: AuthoringPlanEvalCase
) -> tuple[AuthoringPlanEvalCase, bool, str, int, int, str | None]:
    try:
        response = await agent.run(_format_prompt(case))
        input_tokens, output_tokens = _usage_tokens(response)
        passed, reason = _check(case, response.output)
        return case, passed, reason, input_tokens, output_tokens, response.output.model_dump_json()
    except Exception as exc:  # noqa: BLE001 - show model or transport errors per case
        return case, False, f"error: {exc}", 0, 0, None


async def main() -> None:
    model, instructions, model_name = _resolve_model_and_instructions()
    effort = os.environ.get("EVAL_REASONING_EFFORT", "low")
    agent = _build_agent(model, instructions, effort)
    print(f"model: {model_name}  system.md: {bool(instructions)}  reasoning_effort: {effort}")
    results = await asyncio.gather(*(_run_case(agent, case) for case in CASES))

    print(f"\n{'CASE':<30} {'RESULT':<7} DETAIL")
    print("-" * 100)
    passed = 0
    total_input = total_output = 0
    for case, ok, reason, input_tokens, output_tokens, raw_output in results:
        passed += int(ok)
        total_input += input_tokens
        total_output += output_tokens
        detail = reason
        if not ok and raw_output:
            detail = f"{reason} | output={raw_output}"
        print(f"{case.id:<30} {'PASS' if ok else 'FAIL':<7} {detail}")

    total = len(results)
    cost = _cost(model_name, total_input, total_output)
    print("-" * 100)
    print(f"{passed}/{total} passed ({100 * passed // total}%)")
    print(f"tokens: {total_input} in / {total_output} out")
    if cost is not None:
        print(f"cost: ${cost:.5f} total (${cost / total:.6f}/case)")
    print(
        "Verdict: this measures production-plan authoring adherence only; it does not "
        "execute the compiler or full lineage validation."
    )


if __name__ == "__main__":
    asyncio.run(main())
