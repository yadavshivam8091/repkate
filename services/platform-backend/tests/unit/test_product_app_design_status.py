"""A section not yet published reads differently from one that genuinely failed.

Found live (2026-08-15): both wrote `DesignStatus.failed`, sharing the same
status a user sees on an app screen — a section nobody had switched on yet
looked identical to one whose design had actually broken.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_app_service.constants import DesignStatus
from repkate_backend.modules.workflow_app_service.spec.worker import SectionDesignWorker

MESSAGE = {
    "section_id": "pasec_1",
    "section_name": "Filings",
    "account_id": "acc_1",
    "workflow_id": "wf_1",
}


class _FakeRepo:
    def __init__(self) -> None:
        self.unpublished: list[str] = []
        self.failed: list[tuple[str, str]] = []

    async def latest_transformer(self, section_id: str) -> None:
        return None

    async def mark_section_unpublished(self, section_id: str) -> None:
        self.unpublished.append(section_id)

    async def mark_section_failed(self, section_id: str, reason: str) -> None:
        self.failed.append((section_id, reason))


class _NotLiveWorkflows:
    """No live version — the workflow has never been published."""

    async def get_live(self, workflow_id: str, account_id: str) -> None:
        return None


class _UnreachableFacts:
    """Fails loudly if reached — `get_live` returning None must short-circuit
    before facts are ever built."""

    async def facts_for(self, workflow_json: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("facts should never be built for an unpublished workflow")


class _UnreachableDesign:
    async def design(self, **kwargs: Any) -> Any:
        raise AssertionError("design should never run for an unpublished workflow")


def _worker(repo: _FakeRepo, workflows: Any) -> SectionDesignWorker:
    return SectionDesignWorker(
        queue=None,  # type: ignore[arg-type]
        repository=repo,  # type: ignore[arg-type]
        design=_UnreachableDesign(),  # type: ignore[arg-type]
        facts=_UnreachableFacts(),  # type: ignore[arg-type]
        workflows=workflows,
    )


async def test_an_unpublished_workflow_is_not_a_design_failure() -> None:
    repo = _FakeRepo()

    await _worker(repo, _NotLiveWorkflows()).handle(MESSAGE)

    assert repo.unpublished == ["pasec_1"]
    assert repo.failed == [], "nothing was attempted, so nothing failed"


def test_unpublished_is_a_real_status_value_distinct_from_failed() -> None:
    assert DesignStatus.unpublished != DesignStatus.failed
    assert DesignStatus.unpublished.value == "unpublished"
