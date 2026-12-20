"""Switching an app on.

One button, every section underneath. The rules that matter: a section already
live is left alone, what is still missing is gathered across ALL sections and
deduped before anything publishes, and a failure part-way does not un-publish
what already went live.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.workflow_app_service.constants import AppStatus
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService
from repkate_backend.shared.interactions import from_connection, from_declared_input


def _section(section_id: str, name: str) -> SimpleNamespace:
    return SimpleNamespace(id=section_id, name=name, icon=None)


class FakeRepo:
    def __init__(
        self,
        sections: list[tuple[SimpleNamespace, str | None]],
        status: AppStatus = AppStatus.active,
    ) -> None:
        self._sections = sections
        self.status = status
        self.versions: list[str] = []

    async def get_app(self, app_id: str, account_id: str) -> SimpleNamespace | None:
        return SimpleNamespace(id=app_id, name="Filings app", status=self.status)

    async def list_sections(self, app_id: str) -> list[tuple[SimpleNamespace, str | None]]:
        return self._sections

    async def set_status(self, app_id: str, account_id: str, status: AppStatus) -> SimpleNamespace:
        self.status = status
        return SimpleNamespace(id=app_id, name="Filings app", status=status)

    async def bump_version(self, app_id: str, reason: str) -> None:
        self.versions.append(reason)


class FakeWorkflowRead:
    """`get_live` returning something IS the published signal; `drafts` are the
    workflows carrying unpublished edits on top of it."""

    def __init__(self, live: set[str], drafts: set[str] | None = None) -> None:
        self._live = live
        self._drafts = drafts or set()

    async def get_live(self, workflow_id: str, account_id: str) -> Any | None:
        return object() if workflow_id in self._live else None

    async def has_pending_draft(self, workflow_id: str, account_id: str) -> bool:
        return workflow_id in self._drafts


class FakePublisher:
    def __init__(
        self,
        outstanding: dict[str, list[Any]] | None = None,
        fails: dict[str, str] | None = None,
    ) -> None:
        self._outstanding = outstanding or {}
        self._fails = fails or {}
        self.published: list[str] = []

    async def outstanding(self, workflow_id: str, *, account_id: str) -> list[Any]:
        return self._outstanding.get(workflow_id, [])

    async def publish(self, workflow_id: str, *, caller: Any) -> str | None:
        self.published.append(workflow_id)
        return self._fails.get(workflow_id)


def _service(
    repo: FakeRepo,
    publisher: FakePublisher,
    live: set[str],
    drafts: set[str] | None = None,
) -> WorkflowAppService:
    return WorkflowAppService(
        repo,  # type: ignore[arg-type]
        workflow_read=FakeWorkflowRead(live, drafts),  # type: ignore[arg-type]
        publisher=publisher,  # type: ignore[arg-type]
    )


SECTIONS = [
    (_section("pasec_1", "Filings"), "wf_1"),
    (_section("pasec_2", "Reminders"), "wf_2"),
]


async def test_every_section_goes_live_together() -> None:
    publisher = FakePublisher()

    result = await _service(FakeRepo(SECTIONS), publisher, live=set()).publish_app(
        "papp_1", account_id="acc_1", caller=object()
    )

    assert result.live is True
    assert publisher.published == ["wf_1", "wf_2"]
    assert [(row.name, row.live) for row in result.sections] == [
        ("Filings", True), ("Reminders", True),
    ]


async def test_a_section_already_live_is_left_alone() -> None:
    """Adding a section later and pressing Publish again must not re-deploy the
    healthy ones — a running schedule would be torn down and rebuilt for nothing."""
    publisher = FakePublisher()

    result = await _service(FakeRepo(SECTIONS), publisher, live={"wf_1"}).publish_app(
        "papp_1", account_id="acc_1", caller=object()
    )

    assert publisher.published == ["wf_2"]
    assert result.live is True
    assert all(row.live for row in result.sections)


async def test_what_is_missing_is_asked_once_across_the_whole_app() -> None:
    """Two sections both needing Gmail is ONE thing to connect. Asking per
    section is why connections were kept out of the setup card at all."""
    gmail = from_connection(key="connector_ref:gmail", label="Gmail")
    publisher = FakePublisher(
        outstanding={
            "wf_1": [gmail, from_declared_input("gstin", {})],
            "wf_2": [from_connection(key="connector_ref:gmail", label="Gmail")],
        }
    )

    result = await _service(FakeRepo(SECTIONS), publisher, live=set()).publish_app(
        "papp_1", account_id="acc_1", caller=object()
    )

    assert [item.key for item in result.outstanding] == ["connector_ref:gmail", "inputs.gstin"]
    # Nothing published: an app live in parts is not a state a user should be in.
    assert publisher.published == []
    assert result.live is False


async def test_one_failure_does_not_undo_what_already_published() -> None:
    """A workflow that went live may already have scheduled itself; reversing
    that is worse than saying which section still needs attention."""
    publisher = FakePublisher(fails={"wf_2": "Scheduler rejected the cron."})

    result = await _service(FakeRepo(SECTIONS), publisher, live=set()).publish_app(
        "papp_1", account_id="acc_1", caller=object()
    )

    assert publisher.published == ["wf_1", "wf_2"]
    assert result.live is False
    assert [(row.name, row.live, row.error) for row in result.sections] == [
        ("Filings", True, None),
        ("Reminders", False, "Scheduler rejected the cron."),
    ]


async def test_a_section_with_no_workflow_is_reported_not_skipped() -> None:
    publisher = FakePublisher()

    result = await _service(
        FakeRepo([(_section("pasec_3", "Empty"), None)]), publisher, live=set()
    ).publish_app("papp_1", account_id="acc_1", caller=object())

    assert result.live is False
    assert result.sections[0].error == "This section has no workflow behind it."


async def test_a_live_section_with_unpublished_edits_is_published_not_skipped() -> None:
    """What "Publish changes" is FOR.

    Publishing skips whatever is already live so that adding a part later does
    not re-deploy healthy ones. That test used to be liveness ALONE, which also
    skipped a live section with edits waiting — so the button reported success
    and promoted nothing.
    """
    publisher = FakePublisher()
    service = _service(FakeRepo(SECTIONS), publisher, live={"wf_1", "wf_2"}, drafts={"wf_1"})

    result = await service.publish_app("papp_1", account_id="acc_1", caller=object())

    # Only the one with changes waiting; the untouched live section is left alone.
    assert publisher.published == ["wf_1"]
    assert result.live is True


async def test_a_live_section_with_nothing_waiting_is_left_alone() -> None:
    publisher = FakePublisher()
    service = _service(FakeRepo(SECTIONS), publisher, live={"wf_1", "wf_2"})

    result = await service.publish_app("papp_1", account_id="acc_1", caller=object())

    assert publisher.published == []
    assert result.live is True


async def test_a_draft_app_is_activated_once_every_part_is_live() -> None:
    repo = FakeRepo(SECTIONS, status=AppStatus.draft)

    result = await _service(repo, FakePublisher(), live=set()).publish_app(
        "papp_1", account_id="acc_1", caller=object()
    )

    assert result.live is True
    assert repo.status is AppStatus.active
    assert repo.versions == ["activated"]


async def test_a_draft_app_stays_draft_while_anything_is_outstanding() -> None:
    repo = FakeRepo(SECTIONS, status=AppStatus.draft)
    publisher = FakePublisher(
        outstanding={"wf_1": [from_connection(key="connector_ref:gmail", label="Gmail")]}
    )

    result = await _service(repo, publisher, live=set()).publish_app(
        "papp_1", account_id="acc_1", caller=object()
    )

    assert result.live is False
    assert repo.status is AppStatus.draft
