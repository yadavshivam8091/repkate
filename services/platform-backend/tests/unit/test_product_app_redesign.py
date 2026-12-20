"""A republish only pays for a design when the workflow actually changed."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.workflow_app_service.spec.worker import SectionDesignWorker

MESSAGE = {
    "section_id": "pasec_1",
    "section_name": "Filings",
    "account_id": "acc_1",
    "workflow_id": "wf_1",
}
DOCUMENT: dict[str, Any] = {"name": "GST", "steps": [{"id": "file_return"}]}
#: The version's stored hash — the platform already answers "did this change".
LIVE_SHA = "sha-of-the-live-document"


class FakeRepo:
    def __init__(
        self, previous: SimpleNamespace | None, *, pinned_sha: str | None = None
    ) -> None:
        self._previous = previous
        #: What the SOURCE was last designed against — the fingerprint moved
        #: there with run projection, because it describes the feed.
        self._pinned_sha = pinned_sha
        self.repinned: dict[str, Any] = {}
        self.stored: dict[str, Any] = {}
        self.failed: list[str] = []

    async def latest_transformer(self, section_id: str) -> SimpleNamespace | None:
        return self._previous

    async def section_spec(self, section_id: str) -> None:
        return None

    async def source_fingerprint(self, section_id: str, workflow_id: str) -> str | None:
        return self._pinned_sha

    async def repin_source(self, **kwargs: Any) -> None:
        self.repinned = kwargs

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


class FakeDesign:
    """Fails loudly if called — the point of the test is that it is not."""

    def __init__(self) -> None:
        self.calls = 0

    async def design(self, **kwargs: Any) -> SimpleNamespace:
        self.calls += 1
        return SimpleNamespace(
            section=SimpleNamespace(
                archetype="utility",
                model_dump=lambda **_: {"archetype": "utility"},
            ),
            transformer=SimpleNamespace(model_dump=lambda **_: {"out": {"subject": "x"}}),
            source="derived",
        )


def _worker(repo: FakeRepo, design: FakeDesign) -> SectionDesignWorker:
    return SectionDesignWorker(
        queue=None,  # type: ignore[arg-type]
        repository=repo,  # type: ignore[arg-type]
        design=design,  # type: ignore[arg-type]
        facts=FakeFacts(),  # type: ignore[arg-type]
        workflows=FakeWorkflows(),  # type: ignore[arg-type]
    )


async def test_an_unchanged_republish_repins_instead_of_designing() -> None:
    previous = SimpleNamespace(transform={"out": {"subject": "x"}}, source="derived")
    repo = FakeRepo(previous, pinned_sha=LIVE_SHA)
    design = FakeDesign()

    await _worker(repo, design).handle(MESSAGE)

    assert design.calls == 0
    # Only the FEED's pin moves. With one lens per section there is no
    # transform to copy forward — the lens already is the section's.
    assert repo.repinned["workflow_version_id"] == "wfv_2"
    assert repo.repinned["content_sha256"] == LIVE_SHA
    assert "transform" not in repo.repinned
    assert not repo.stored


async def test_an_edited_workflow_is_designed_again() -> None:
    previous = SimpleNamespace(transform={"out": {"subject": "x"}}, source="derived")
    repo = FakeRepo(previous, pinned_sha="a-different-document")
    design = FakeDesign()

    await _worker(repo, design).handle(MESSAGE)

    assert design.calls == 1
    assert repo.stored["content_sha256"] == LIVE_SHA
    assert not repo.repinned


async def test_a_first_publish_has_nothing_to_reuse() -> None:
    repo = FakeRepo(None)
    design = FakeDesign()

    await _worker(repo, design).handle(MESSAGE)

    assert design.calls == 1
    assert not repo.repinned
