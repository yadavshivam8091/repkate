"""Unit tests for the generic ConfidenceService (in-memory repo, no DB)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.confidence import (
    ConfidenceService,
    ConfidenceSignal,
)


class FakeConfidenceRepo:
    """In-memory ConfidenceRecordRepository for tests."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], Any] = {}

    async def get(self, namespace: str, subject_key: str) -> Any:
        return self.rows.get((namespace, subject_key))

    async def upsert(
        self,
        *,
        namespace: str,
        subject_key: str,
        successes: float,
        failures: float,
        score: float,
        last_outcome: str | None,
        dimensions: dict[str, Any],
        account_id: str | None,
    ) -> Any:
        rec = SimpleNamespace(
            namespace=namespace,
            subject_key=subject_key,
            successes=successes,
            failures=failures,
            score=score,
            last_outcome=last_outcome,
            dimensions_json=dimensions,
            account_id=account_id,
        )
        self.rows[(namespace, subject_key)] = rec
        return rec

    async def get_many(self, namespace: str, subject_keys: list[str]) -> dict[str, Any]:
        return {
            r.subject_key: r
            for (ns, sk), r in self.rows.items()
            if ns == namespace and sk in subject_keys
        }

    async def query(self, namespace: str, dimensions: dict[str, Any]) -> list[Any]:
        return [
            r
            for (ns, _), r in self.rows.items()
            if ns == namespace
            and all(r.dimensions_json.get(k) == v for k, v in dimensions.items())
        ]


def _service() -> tuple[ConfidenceService, FakeConfidenceRepo]:
    repo = FakeConfidenceRepo()
    return ConfidenceService(repo), repo  # type: ignore[arg-type]


def _signal(success: bool, **kw: Any) -> ConfidenceSignal:
    return ConfidenceSignal(
        namespace=kw.pop("namespace", "browser_recipe"),
        subject_key=kw.pop("subject_key", "recipe:r1/step:s1"),
        success=success,
        **kw,
    )


@pytest.mark.asyncio
async def test_unknown_subject_scores_zero_and_gates_explore() -> None:
    service, _ = _service()
    assert await service.score("browser_recipe", "missing") == 0.0
    assert await service.gate("browser_recipe", "missing") == "explore"


@pytest.mark.asyncio
async def test_repeated_success_raises_score_to_replay() -> None:
    service, _ = _service()
    for _ in range(20):
        await service.record(_signal(True))
    assert await service.gate("browser_recipe", "recipe:r1/step:s1") == "replay"


@pytest.mark.asyncio
async def test_failures_degrade_back_to_explore() -> None:
    service, _ = _service()
    for _ in range(20):
        await service.record(_signal(True))
    for _ in range(10):
        await service.record(_signal(False))
    assert await service.gate("browser_recipe", "recipe:r1/step:s1") == "explore"


@pytest.mark.asyncio
async def test_namespaces_are_isolated() -> None:
    """Same subject_key in different namespaces are independent subjects."""
    service, _ = _service()
    for _ in range(20):
        await service.record(_signal(True, namespace="browser_recipe", subject_key="k"))
    assert await service.gate("browser_recipe", "k") == "replay"
    assert await service.gate("composer_plan", "k") == "explore"


@pytest.mark.asyncio
async def test_snapshot_pushes_score_and_gate_for_embedding() -> None:
    """The push side: snapshot returns {score, gate} per subject for embedding."""
    service, _ = _service()
    for _ in range(20):
        await service.record(_signal(True, subject_key="recipe:r1/step:trusted"))

    snap = await service.snapshot(
        "browser_recipe", ["recipe:r1/step:trusted", "recipe:r1/step:unseen"]
    )
    assert snap["recipe:r1/step:trusted"].gate == "replay"
    assert snap["recipe:r1/step:trusted"].score >= 0.70
    # Unknown subject → untrusted → explore (no record yet).
    assert snap["recipe:r1/step:unseen"].score == 0.0
    assert snap["recipe:r1/step:unseen"].gate == "explore"


def test_recipe_confidence_key_is_stable_and_hierarchical() -> None:
    from repkate_backend.modules.workflow_service.definition.confidence_keys import (
        RECIPE_NAMESPACE,
        recipe_confidence_key,
    )

    ns, key = recipe_confidence_key("r1", "s1")
    assert ns == RECIPE_NAMESPACE
    assert key == "recipe:r1/step:s1"
    # Producer (signal) and annotator (snapshot) build the identical key.
    assert recipe_confidence_key("r1", "s1", "ss1", "text") == (
        RECIPE_NAMESPACE,
        "recipe:r1/step:s1/substep:ss1/strategy:text",
    )


@pytest.mark.asyncio
async def test_query_rolls_up_by_dimensions() -> None:
    service, _ = _service()
    await service.record(
        _signal(True, subject_key="recipe:gst/step:1", dimensions={"portal": "gst"})
    )
    await service.record(
        _signal(True, subject_key="recipe:gst/step:2", dimensions={"portal": "gst"})
    )
    await service.record(
        _signal(True, subject_key="recipe:it/step:1", dimensions={"portal": "income_tax"})
    )
    gst = await service.query("browser_recipe", {"portal": "gst"})
    assert len(gst) == 2
