"""Guard-efficacy eval — does the deterministic wall accept the good and reject the bad?

Whole-document authoring puts the model in charge of the entire workflow JSON, so
these guards are the only thing preventing a silent regression. Every candidate in
the corpus is schema-valid, meaning pydantic accepts all of them: any guard that
stops firing lets that document through to storage.

Measures, over `cases.GUARD_CASES`:

  * false rejects  — legitimate edits refused (breaks the product: the agent can
                     never complete a valid change)
  * false accepts  — bad documents allowed through (corrupts workflows silently)
  * misattribution — caught, but by the wrong guard, so the model is handed a
                     correction that doesn't describe its actual mistake

No model and no network: this is the half that belongs in CI.

Run:
    uv run python -m eval.authoring.guards_eval
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from repkate_backend.modules.workflow_service.authoring.authoring_guards import (
    check_condition_steps,
    check_conditional_request,
    check_identity_preserved,
    check_references,
    check_step_ids_preserved,
)
from repkate_backend.modules.workflow_service.definition.schemas import WorkflowJson

from .cases import GUARD_CASES, GuardCase, GuardName

#: Guard name → the function that owns it. Run in this order, first violation wins —
#: mirroring `authoring.guards.run_guards`, but attributing the rejection so a
#: mis-attributed catch is visible instead of counting as a clean pass.
_GUARDS: tuple[tuple[GuardName, object], ...] = (
    ("identity", check_identity_preserved),
    ("step_ids", check_step_ids_preserved),
    ("conditional", check_conditional_request),
    ("condition_steps", check_condition_steps),
    ("references", check_references),
)


@dataclass
class Outcome:
    case: GuardCase
    verdict: str          # "accept" | "reject"
    guard: GuardName      # which guard rejected ("none" when accepted)
    message: str          # the correction the model would receive

    @property
    def passed(self) -> bool:
        return self.verdict == self.case.verdict

    @property
    def misattributed(self) -> bool:
        """Caught, but not by the guard that should own it."""
        return (
            self.verdict == "reject"
            and self.case.verdict == "reject"
            and self.case.guard != "none"
            and self.guard != self.case.guard
        )


def _evaluate(case: GuardCase) -> Outcome:
    base = WorkflowJson.model_validate(case.base) if case.base else None
    candidate = WorkflowJson.model_validate(case.candidate)

    for name, guard in _GUARDS:
        if name == "identity":
            violation = guard(base, candidate)
        elif name == "step_ids":
            violation = guard(base, candidate, allow_removal=case.allow_removal)
        elif name == "conditional":
            violation = guard(case.request, candidate, expected=case.expects_condition)
        else:
            violation = guard(candidate)
        if violation is not None:
            return Outcome(case, "reject", name, violation)
    return Outcome(case, "accept", "none", "")


def main() -> int:
    outcomes = [_evaluate(case) for case in GUARD_CASES]

    false_accepts = [o for o in outcomes if o.case.verdict == "reject" and not o.passed]
    false_rejects = [o for o in outcomes if o.case.verdict == "accept" and not o.passed]
    misattributed = [o for o in outcomes if o.misattributed]
    passed = [o for o in outcomes if o.passed]

    print("\nGUARD EFFICACY — whole-document authoring")
    print("=" * 74)
    for o in outcomes:
        mark = "PASS" if o.passed else "FAIL"
        note = ""
        if o.misattributed:
            mark, note = "WARN", f"  (expected {o.case.guard}, got {o.guard})"
        print(f"  [{mark}] {o.case.id:<44} {o.verdict:<7}{o.guard}{note}")
        if not o.passed:
            print(f"         expected {o.case.verdict} — {o.case.why}")
            if o.message:
                print(f"         guard said: {o.message[:120]}")

    total = len(outcomes)
    print("-" * 74)
    print(f"  passed          {len(passed)}/{total}")
    print(f"  FALSE ACCEPTS   {len(false_accepts)}   (bad documents that would be saved)")
    print(f"  false rejects   {len(false_rejects)}   (valid edits the agent cannot complete)")
    print(f"  misattributed   {len(misattributed)}   (caught, wrong correction shown)")

    if false_accepts:
        print("\n  A false accept means a schema-valid but WRONG workflow reaches storage:")
        for o in false_accepts:
            print(f"    - {o.case.id}: {o.case.why}")

    # Misattribution is a message-quality problem, not a safety one — warn, don't fail.
    return 1 if (false_accepts or false_rejects) else 0


if __name__ == "__main__":
    sys.exit(main())
