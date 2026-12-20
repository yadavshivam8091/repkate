"""A redesign that can't beat validation keeps the section that was working
rather than breaking it — "publish never blocks" applies to a section too,
not just to the workflow's own publish gate.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.workflow_app_service.spec.service import SectionDesignError
from repkate_backend.modules.workflow_app_service.spec.worker import SectionDesignWorker

MESSAGE = {
    "section_id": "pasec_1",
    "section_name": "Filings",
    "account_id": "acc_1",
    "workflow_id": "wf_1",
}
DOCUMENT: dict[str, Any] = {"name": "GST", "steps": [{"id": "file_return"}]}
LIVE_SHA = "sha-of-the-live-document"


class FakeRepo:
    def __init__(
        self, previous: SimpleNamespace | None, stored_spec: dict[str, Any] | None = None
    ) -> None:
        self._previous = previous
        self._stored_spec = stored_spec
        self.repinned: dict[str, Any] = {}
        self.stored: dict[str, Any] = {}
        self.failed: list[str] = []
        self.reviewed_flagged: list[str] = []

    async def latest_transformer(self, section_id: str) -> SimpleNamespace | None:
        return self._previous

    async def section_spec(self, section_id: str) -> dict[str, Any] | None:
        return self._stored_spec

    async def source_fingerprint(self, section_id: str, workflow_id: str) -> str | None:
        #: Never matches LIVE_SHA, so every test here takes the design path.
        return "a-different-document"

    async def repin_source(self, **kwargs: Any) -> None:
        self.repinned = kwargs

    async def flag_needs_review(self, section_id: str) -> None:
        self.reviewed_flagged.append(section_id)

    async def store_section_design(self, **kwargs: Any) -> None:
        self.stored = kwargs

    async def mark_section_failed(self, section_id: str, reason: str) -> None:
        self.failed.append(reason)


class FakeWorkflows:
    async def get_live(self, workflow_id: str, account_id: str) -> SimpleNamespace:
        return SimpleNamespace(
            workflow_json=DOCUMENT, workflow_version_id="wfv_2", content_sha256=LIVE_SHA
        )

    async def template_app_spec(self, workflow_id: str, account_id: str) -> None:
        return None


class FakeFacts:
    async def facts_for(self, workflow_json: dict[str, Any]) -> dict[str, Any]:
        return {"archetype": "utility"}


class _AlwaysFailsDesign:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def design(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        raise SectionDesignError("Couldn't design 'Filings': [unknown_input] bad ref")


def _worker(repo: FakeRepo, design: Any) -> SectionDesignWorker:
    return SectionDesignWorker(
        queue=None,  # type: ignore[arg-type]
        repository=repo,  # type: ignore[arg-type]
        design=design,  # type: ignore[arg-type]
        facts=FakeFacts(),  # type: ignore[arg-type]
        workflows=FakeWorkflows(),  # type: ignore[arg-type]
    )


def _authored_previous() -> SimpleNamespace:
    return SimpleNamespace(
        transform={"out": {"subject": "{{$.inputs.gstin}}"}}, source="authored"
    )


async def test_a_failed_redesign_keeps_the_prior_lens_instead_of_failing() -> None:
    repo = FakeRepo(_authored_previous(), stored_spec={"entity_label": "Filing"})
    design = _AlwaysFailsDesign()

    await _worker(repo, design).handle(MESSAGE)

    # The lens is left exactly as it stands — with one per section there is
    # nothing to copy — and only the feed's pin moves, so the next publish
    # compares against the version actually running.
    assert repo.repinned["workflow_version_id"] == "wfv_2"
    assert "transform" not in repo.repinned
    assert repo.reviewed_flagged == ["pasec_1"]
    assert repo.failed == []
    assert not repo.stored


async def test_prior_spec_is_offered_to_the_designer_as_context() -> None:
    repo = FakeRepo(_authored_previous(), stored_spec={"entity_label": "Filing"})
    design = _AlwaysFailsDesign()

    await _worker(repo, design).handle(MESSAGE)

    assert design.calls[0]["prior_spec"] == {"entity_label": "Filing"}


async def test_a_first_design_that_fails_has_nothing_to_fall_back_to() -> None:
    repo = FakeRepo(None)
    design = _AlwaysFailsDesign()

    await _worker(repo, design).handle(MESSAGE)

    assert repo.failed == ["Couldn't design 'Filings': [unknown_input] bad ref"]
    assert not repo.repinned
    assert repo.reviewed_flagged == []


async def test_a_derived_prior_source_gets_no_prior_spec_context() -> None:
    """Only an authored prior is worth re-showing to the model — a template
    copy already has its own frozen spec to fall back to."""
    previous = SimpleNamespace(
        transform={"out": {"subject": "{{$.inputs.gstin}}"}}, source="derived"
    )
    repo = FakeRepo(previous, stored_spec={"entity_label": "Filing"})
    design = _AlwaysFailsDesign()

    await _worker(repo, design).handle(MESSAGE)

    assert design.calls[0]["prior_spec"] is None
    # Still falls back on failure — "derived" is still something that worked.
    assert repo.repinned["workflow_version_id"] == "wfv_2"
