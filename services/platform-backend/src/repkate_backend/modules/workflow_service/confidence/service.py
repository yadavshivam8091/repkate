"""ConfidenceService — the generic reputation engine (stateful, event-driven). Knows nothing about recipes/workflows: it scores an opaque ``(namespace,"""

from __future__ import annotations

from typing import Any

from repkate_backend.core.base import BaseService

from .confidence_record import ConfidenceRecord
from .confidence_records import ConfidenceRecordRepository
from .schemas import ConfidenceSignal
from .scoring import Confidence, ConfidenceSnapshot, GateDecision, ScoringPolicy


class ConfidenceService(BaseService):
    def __init__(
        self,
        repository: ConfidenceRecordRepository,
        policy: ScoringPolicy | None = None,
    ) -> None:
        self._repo = repository
        self._policy = policy or ScoringPolicy()

    async def record(self, signal: ConfidenceSignal) -> ConfidenceRecord:
        existing = await self._repo.get(signal.namespace, signal.subject_key)
        prior = (
            Confidence(
                successes=existing.successes,
                failures=existing.failures,
                score=existing.score,
            )
            if existing is not None
            else self._policy.seed()
        )
        updated = self._policy.record(prior, success=signal.success, weight=signal.weight)
        return await self._repo.upsert(
            namespace=signal.namespace,
            subject_key=signal.subject_key,
            successes=updated.successes,
            failures=updated.failures,
            score=updated.score,
            last_outcome="success" if signal.success else "failure",
            dimensions=signal.dimensions,
            account_id=signal.account_id,
        )

    async def snapshot(
        self, namespace: str, subject_keys: list[str]
    ) -> dict[str, ConfidenceSnapshot]:
        """Batch ``{score, gate}`` for embedding into a workflow at assembly time.

        This is the PUSH side: the backend calls this to bake confidence into the
        shipped workflow, so the sandbox agent reads ``gate``/``score`` from the
        workflow and never calls back. Unknown subjects → score 0.0 → ``explore``.
        """
        rows = await self._repo.get_many(namespace, subject_keys)
        out: dict[str, ConfidenceSnapshot] = {}
        for key in subject_keys:
            row = rows.get(key)
            score = row.score if row is not None else 0.0
            out[key] = ConfidenceSnapshot(score=score, gate=self._policy.gate(score))
        return out

    async def gate(self, namespace: str, subject_key: str) -> GateDecision:
        """Single-subject gate. Backend-side helper (e.g. the refiner); not agent-facing."""
        return self._policy.gate(await self.score(namespace, subject_key))

    async def score(self, namespace: str, subject_key: str) -> float:
        record = await self._repo.get(namespace, subject_key)
        return record.score if record is not None else 0.0

    async def query(self, namespace: str, dimensions: dict[str, Any]) -> list[ConfidenceRecord]:
        return await self._repo.query(namespace, dimensions)
