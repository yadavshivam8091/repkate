"""Two promises about a section that changed under someone.

A workflow edit rebuilds the screen — the person who set it up has to be told,
not silently handed different columns. And a section nobody can answer must not
be removable while someone is still waiting on it.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_app_service.constants import AppStatus
from repkate_backend.modules.workflow_app_service.exceptions import SectionBusyError
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService
from repkate_backend.modules.workflow_app_service.spec.worker import SectionDesignWorker

MESSAGE = {
    "section_id": "pasec_1",
    "section_name": "Filings",
    "account_id": "acc_1",
    "workflow_id": "wf_1",
}


class DesignRepo:
    def __init__(
        self, previous: SimpleNamespace | None, *, pinned_sha: str | None = None
    ) -> None:
        self._previous = previous
        self._pinned_sha = pinned_sha
        self.stored: dict[str, Any] = {}

    async def latest_transformer(self, section_id: str) -> SimpleNamespace | None:
        return self._previous

    async def section_spec(self, section_id: str) -> None:
        return None

    async def source_fingerprint(self, section_id: str, workflow_id: str) -> str | None:
        return self._pinned_sha

    async def repin_source(self, **kwargs: Any) -> None:
        raise AssertionError("should not repin when the document changed")

    async def store_section_design(self, **kwargs: Any) -> None:
        self.stored = kwargs

    async def mark_section_failed(self, section_id: str, reason: str) -> None:
        raise AssertionError(reason)


class Workflows:
    async def get_live(self, workflow_id: str, account_id: str) -> SimpleNamespace:
        return SimpleNamespace(
            workflow_json={"steps": []}, workflow_version_id="wfv_2", content_sha256="new"
        )

    async def template_app_spec(self, workflow_id: str, account_id: str) -> None:
        return None


class Facts:
    async def facts_for(self, workflow_json: dict[str, Any]) -> dict[str, Any]:
        return {"archetype": "utility"}


class Design:
    async def design(self, **kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(
            section=SimpleNamespace(
                archetype="utility", model_dump=lambda **_: {"archetype": "utility"}
            ),
            transformer=SimpleNamespace(model_dump=lambda **_: {"out": {"subject": "x"}}),
            source="derived",
        )


def _worker(repo: DesignRepo) -> SectionDesignWorker:
    return SectionDesignWorker(
        queue=None,  # type: ignore[arg-type]
        repository=repo,  # type: ignore[arg-type]
        design=Design(),  # type: ignore[arg-type]
        facts=Facts(),  # type: ignore[arg-type]
        workflows=Workflows(),  # type: ignore[arg-type]
    )


async def test_a_changed_workflow_flags_the_section_for_review() -> None:
    # There WAS a design, against a different document.
    repo = DesignRepo(
        SimpleNamespace(transform={}, source="derived"), pinned_sha="old"
    )

    await _worker(repo).handle(MESSAGE)

    assert repo.stored["needs_review"] is True


async def test_a_first_design_is_not_flagged() -> None:
    repo = DesignRepo(None)

    await _worker(repo).handle(MESSAGE)

    # Nothing changed under anyone — there was nothing there before.
    assert repo.stored["needs_review"] is False


class RemovalRepo:
    async def get_app(self, app_id: str, account_id: str) -> SimpleNamespace:
        return SimpleNamespace(id=app_id, account_id=account_id, status=AppStatus.active)

    async def get_section(self, section_id: str, app_id: str) -> SimpleNamespace:
        return SimpleNamespace(id=section_id, name="Filings")

    async def section_workflow_id(self, section_id: str) -> str:
        return "wf_1"

    async def remove_section(self, section_id: str, app_id: str) -> bool:
        raise AssertionError("should not remove while someone is waiting")


class Waiting:
    async def list_pending(self, account_id: str) -> list[dict[str, Any]]:
        return [{"id": "i1", "kind": "approval", "workflow_id": "wf_1"}]


async def test_a_section_someone_is_waiting_on_cannot_be_removed() -> None:
    service = WorkflowAppService(RemovalRepo(), interactions=Waiting())  # type: ignore[arg-type]

    # A pending approval whose section vanished is a question nobody can answer.
    with pytest.raises(SectionBusyError, match="still waiting"):
        await service.remove_section("papp_1", "pasec_1", account_id="acc_1")
