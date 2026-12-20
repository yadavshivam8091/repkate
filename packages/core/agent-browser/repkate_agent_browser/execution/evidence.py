"""Side-effect evidence verification (rev 4 §5.2).

A step's postconditions must PROVE its outcome. ``extract_evidence`` conditions
run a deterministic extraction and persist the result to a durable evidence
store, returning a reference (never the raw value — that lives in the store).
Side-effecting steps are guaranteed a durable postcondition by the linter; this
module is where that guarantee is enforced at run time.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any, Protocol

from repkate_agent_browser.contracts import EvidenceRef, RecipeStep

from .automation import BrowserAutomationPort


class EvidenceStorePort(Protocol):
    """Persist an extracted evidence value durably; return a reference + digest."""

    async def put(self, *, run_id: str, kind: str, value: Any) -> EvidenceRef: ...


class PostconditionUnmet(RuntimeError):
    """A step's postconditions did not hold (outcome unproven)."""


async def verify_postconditions(
    step: RecipeStep,
    *,
    automation: BrowserAutomationPort,
    store: EvidenceStorePort,
    run_id: str,
    redact: Callable[[Any], Any] | None = None,
) -> list[EvidenceRef]:
    """Assert every postcondition; capture extract_evidence as durable refs.

    Raises PostconditionUnmet if any condition fails — the caller decides whether
    that means retry (verify_then_retry) or a human gate.
    """
    evidence: list[EvidenceRef] = []
    for cond in step.postconditions:
        if cond.kind == "extract_evidence":
            if cond.op is None:
                raise PostconditionUnmet(f"{step.id}: extract_evidence without an op")
            result = await automation.extract(cond.op)
            if result.value in (None, ""):
                raise PostconditionUnmet(f"{step.id}: evidence {cond.op.into!r} was empty")
            value = redact(result.value) if redact is not None else result.value
            evidence.append(await store.put(run_id=run_id, kind=cond.op.into, value=value))
        elif not await automation.assert_condition(cond):
            raise PostconditionUnmet(f"{step.id}: postcondition {cond.kind} failed")
    return evidence


def local_digest(value: Any) -> str:
    """Deterministic digest of an evidence value (for in-memory/test stores)."""
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = ["EvidenceStorePort", "PostconditionUnmet", "local_digest", "verify_postconditions"]
