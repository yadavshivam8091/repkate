"""Deterministic browser recipe executor (rev 4 §2, §5, §8).

Ties the pieces together: verify the pinned recipe → replay the journal and
resume at the first unproven step → for each step run the firewall, the
automation action, and postcondition/evidence verification → journal each
transition → classify any failure before deciding retry / gate / heal.

No LLM code path exists here. The executor never calls a model; heal is a
separate job (§9) triggered only by a SELECTOR_DRIFT outcome.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal

from repkate_agent_browser.contracts import (
    ArtifactRef,
    BrowserFailureClass,
    EvidenceRef,
    JournalRecord,
    RecipeEnvelope,
    RecipePin,
    RecipeStep,
)

from ..authoring.digest import verify_pin
from .automation import BrowserAutomationPort, BrowserResourceLimitExceeded
from .classifier import BrowserFailureClassifier
from .evidence import EvidenceStorePort, PostconditionUnmet, verify_postconditions
from .firewall import Firewall
from .journal import RecipeStepJournal

ExecutionStatus = Literal["completed", "needs_attention", "failed"]

#: failure classes that stop the run for a human rather than being retried
_ATTENTION = frozenset(
    {
        BrowserFailureClass.SELECTOR_DRIFT,
        BrowserFailureClass.CAPTCHA_REQUIRED,
        BrowserFailureClass.BOT_WALL,
        BrowserFailureClass.SIDE_EFFECT_UNKNOWN,
        BrowserFailureClass.UNKNOWN,
    }
)


@dataclass
class ExecutionResult:
    status: ExecutionStatus
    outputs: dict[str, Any] = field(default_factory=dict)
    artifacts: list[ArtifactRef] = field(default_factory=list)
    evidence: list[EvidenceRef] = field(default_factory=list)
    failed_step: str | None = None
    failure_class: BrowserFailureClass | None = None
    detail: str = ""


class BudgetExceeded(RuntimeError):
    """A recipe budget (navigations/tabs) was exceeded mid-run."""


class BrowserRecipeExecutor:
    """One executor per browser-backed op. Pure orchestration over injected ports."""

    def __init__(
        self,
        *,
        automation: BrowserAutomationPort,
        firewall: Firewall,
        journal: RecipeStepJournal,
        classifier: BrowserFailureClassifier,
        evidence_store: EvidenceStorePort,
        now: Any,  # Callable[[], str] — timestamp source (no Date.now in scripts)
    ) -> None:
        self._automation = automation
        self._firewall = firewall
        self._journal = journal
        self._classifier = classifier
        self._evidence = evidence_store
        self._now = now
        self._sequence = 0
        self._navigations = 0

    async def run(
        self, envelope: RecipeEnvelope, pin: RecipePin, *, run_id: str, op_id: str
    ) -> ExecutionResult:
        verify_pin(envelope, pin)
        body = envelope.body
        steps = body.steps
        records = self._journal.replay()
        self._sequence = 1 + max((r.sequence for r in records), default=-1)
        resume_id = self._journal.resume_step(records, [s.id for s in steps])
        result = self._restore_result(records)

        if resume_id is None:
            return result

        loop = asyncio.get_running_loop()
        recipe_deadline = loop.time() + body.budgets.recipe_timeout_ms / 1000
        started = False
        for step in steps:
            if not started:
                if step.id == resume_id:
                    started = True
                else:
                    continue
            try:
                remaining = recipe_deadline - loop.time()
                if remaining <= 0:
                    raise BudgetExceeded("recipe timeout exceeded")
                timeout = min(body.budgets.step_timeout_ms / 1000, remaining)
                async with asyncio.timeout(timeout):
                    if _has_ambiguous_side_effect(records, step):
                        await self._verify_ambiguous_side_effect(
                            step, envelope, run_id, op_id, result
                        )
                    else:
                        await self._run_step(step, envelope, run_id, op_id, result)
                    tabs = await self._automation.tab_count()
                    if tabs > body.budgets.max_tabs:
                        raise BudgetExceeded(
                            f"tab count {tabs} exceeds budget {body.budgets.max_tabs}"
                        )
            except TimeoutError:
                return _resource_failure(result, step, "step or recipe timeout exceeded")
            except (BudgetExceeded, BrowserResourceLimitExceeded) as exc:
                return _resource_failure(result, step, str(exc))
            except _StepFailure as failure:
                result.status = "needs_attention" if failure.klass in _ATTENTION else "failed"
                result.failed_step = step.id
                result.failure_class = failure.klass
                result.detail = self._firewall.redact(failure.detail)
                return result
        return result

    def _restore_result(self, records: list[JournalRecord]) -> ExecutionResult:
        snapshots = [
            r.result_ref
            for r in records
            if r.status in {"verified", "skipped"} and r.result_ref
        ]
        if not snapshots:
            return ExecutionResult(status="completed")
        payload = self._journal.load_result(snapshots[-1])
        return ExecutionResult(
            status="completed",
            outputs=dict(payload.get("outputs", {})),
            artifacts=[ArtifactRef.model_validate(v) for v in payload.get("artifacts", [])],
            evidence=[EvidenceRef.model_validate(v) for v in payload.get("evidence", [])],
        )

    async def _verify_ambiguous_side_effect(
        self,
        step: RecipeStep,
        envelope: RecipeEnvelope,
        run_id: str,
        op_id: str,
        result: ExecutionResult,
    ) -> None:
        try:
            evidence = await verify_postconditions(
                step,
                automation=self._automation,
                store=self._evidence,
                run_id=run_id,
                redact=self._firewall.redact_value,
            )
        except PostconditionUnmet as exc:
            self._journal_step(step, run_id, op_id, envelope.sha256, "unknown")
            raise _StepFailure(
                BrowserFailureClass.SIDE_EFFECT_UNKNOWN,
                f"{step.id}: previous side effect cannot be proven; verification required",
            ) from exc
        result.evidence.extend(evidence)
        result_ref = self._journal.save_result(_result_payload(result))
        self._journal_step(
            step, run_id, op_id, envelope.sha256, "verified", result_ref=result_ref
        )

    async def _run_step(
        self,
        step: RecipeStep,
        envelope: RecipeEnvelope,
        run_id: str,
        op_id: str,
        result: ExecutionResult,
    ) -> None:
        if step.when_present is not None and not await self._automation.assert_condition(
            step.when_present
        ):
            result_ref = self._journal.save_result(_result_payload(result))
            self._journal_step(
                step, run_id, op_id, envelope.sha256, "skipped", result_ref=result_ref
            )
            return
        for pre in step.preconditions:
            if not await self._automation.assert_condition(pre):
                raise _StepFailure(BrowserFailureClass.UNKNOWN, f"{step.id}: precondition unmet")

        if step.method == "goto":
            self._navigations += 1
            if self._navigations > envelope.body.budgets.max_navigations:
                raise BudgetExceeded(f"navigation budget {envelope.body.budgets.max_navigations}")

        self._journal_step(step, run_id, op_id, envelope.sha256, "started")
        try:
            current_url = await self._automation.current_url()
            secret_scope = self._firewall.step_has_secret(step)
            if secret_scope:
                await self._automation.begin_secret_scope(self._firewall.allowed_origins)
            try:
                args = await self._firewall.resolve(step, current_url=current_url)
                if step.method == "download":
                    downloaded = await self._automation.download(step, args)
                    if step.into:
                        result.outputs[step.into] = downloaded.filename
                    result.artifacts.append(_to_artifact_ref(downloaded))
                elif step.method == "extract" and step.extract_op is not None:
                    extracted = await self._automation.extract(step.extract_op)
                    result.outputs[extracted.into] = self._firewall.redact_value(extracted.value)
                else:
                    await self._automation.execute(step, args)
                self._journal_step(step, run_id, op_id, envelope.sha256, "completed")
                evidence = await verify_postconditions(
                    step,
                    automation=self._automation,
                    store=self._evidence,
                    run_id=run_id,
                    redact=self._firewall.redact_value,
                )
            finally:
                if secret_scope:
                    await self._automation.end_secret_scope()
            result.evidence.extend(evidence)
            result_ref = self._journal.save_result(_result_payload(result))
            self._journal_step(
                step, run_id, op_id, envelope.sha256, "verified", result_ref=result_ref
            )
        except PostconditionUnmet as exc:
            # outcome unproven — side-effecting steps stop for a human (never blind retry)
            self._journal_step(step, run_id, op_id, envelope.sha256, "unknown")
            klass = (
                BrowserFailureClass.SIDE_EFFECT_UNKNOWN
                if step.side_effecting
                else BrowserFailureClass.UNKNOWN
            )
            raise _StepFailure(klass, str(exc)) from exc
        except _StepFailure:
            raise
        except BrowserResourceLimitExceeded:
            raise
        except Exception as exc:  # noqa: BLE001 - classify every raw failure (§8)
            klass = await self._classifier.classify(
                exc, check=self._automation.assert_condition
            )
            raise _StepFailure(klass, f"{step.id}: {type(exc).__name__}: {exc}") from exc

    def _journal_step(
        self,
        step: RecipeStep,
        run_id: str,
        op_id: str,
        digest: str,
        status: str,
        *,
        result_ref: str | None = None,
    ) -> None:
        record = JournalRecord(
            run_id=run_id, op_id=op_id, recipe_digest=digest, step_id=step.id,
            attempt=1, sequence=self._sequence, status=status,  # type: ignore[arg-type]
            ts=self._now(),
            result_ref=result_ref,
        )
        self._sequence += 1
        self._journal.append(record, durable=step.side_effecting)


class _StepFailure(Exception):
    def __init__(self, klass: BrowserFailureClass, detail: str) -> None:
        super().__init__(detail)
        self.klass = klass
        self.detail = detail


def _to_artifact_ref(downloaded: Any) -> ArtifactRef:
    return ArtifactRef(
        artifact_ref=f"file://{downloaded.path}",
        sha256=downloaded.sha256,
        size=downloaded.size,
        media_type=downloaded.media_type,
        filename=downloaded.filename,
    )


def _has_ambiguous_side_effect(records: list[JournalRecord], step: RecipeStep) -> bool:
    if not step.side_effecting:
        return False
    statuses = [record.status for record in records if record.step_id == step.id]
    return bool(statuses) and statuses[-1] in {"started", "completed", "unknown"}


def _result_payload(result: ExecutionResult) -> dict[str, Any]:
    return {
        "outputs": result.outputs,
        "artifacts": [value.model_dump(mode="json") for value in result.artifacts],
        "evidence": [value.model_dump(mode="json") for value in result.evidence],
    }


def _resource_failure(
    result: ExecutionResult, step: RecipeStep, detail: str
) -> ExecutionResult:
    result.status = "failed"
    result.failed_step = step.id
    result.failure_class = BrowserFailureClass.RESOURCE_LIMIT
    result.detail = detail
    return result


__all__ = ["BrowserRecipeExecutor", "BudgetExceeded", "ExecutionResult", "ExecutionStatus"]
