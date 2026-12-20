"""A section keeps its provenance whether it is added at create time or later.

`kind` and `capability_ref` are what let a section's screen be derived from the
capability's own schema instead of costing a model call — so losing them on one
of the two paths made the same connector behave differently depending on when it
was added.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_app_service.constants import SourceKind
from repkate_backend.modules.workflow_app_service.repository import NewSection
from repkate_backend.modules.workflow_app_service.schemas import SectionCreate
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService


class FakeRepo:
    """Captures the NewSection handed to `add_section`."""

    def __init__(self) -> None:
        self.received: NewSection | None = None

    async def get_app(self, app_id: str, account_id: str) -> Any:
        return SimpleNamespace(id=app_id, account_id=account_id, name="Service Requests")

    async def add_section(self, *, app_id: str, new_section: NewSection) -> Any:
        self.received = new_section
        return SimpleNamespace(id="sec_1", name=new_section.name)

    async def bump_version(self, *args: Any, **kwargs: Any) -> None:
        return None


# ── the derivation itself ──────────────────────────────────────────────────


def test_kind_is_derived_from_the_capability_ref() -> None:
    assert NewSection(name="n", workflow_id="wf_1").kind is SourceKind.workflow
    assert (
        NewSection(name="n", workflow_id="wf_1", capability_ref="agent.draft_reply").kind
        is SourceKind.agent
    )
    assert (
        NewSection(
            name="n", workflow_id="wf_1", capability_ref="connector.gstin.lookup"
        ).kind
        is SourceKind.connector
    )


# ── the path that used to drop it ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_add_section_carries_the_capability_ref_through() -> None:
    repo = FakeRepo()
    service = _service(repo, "wf_new")

    await _add(
        service,
        repo,
        "papp_1",
        SectionCreate(name="Look up a GSTIN", capability_ref="connector.gstin.lookup"),
    )

    assert repo.received is not None
    assert repo.received.capability_ref == "connector.gstin.lookup"
    # The whole point: derived, not hardcoded to `workflow`.
    assert repo.received.kind is SourceKind.connector


@pytest.mark.asyncio
async def test_a_plain_workflow_section_still_reads_as_a_workflow() -> None:
    repo = FakeRepo()
    service = _service(repo, "wf_existing")

    await _add(
        service,
        repo,
        "papp_1",
        SectionCreate(name="Evening summary", workflow_id="wf_existing"),
    )

    assert repo.received is not None
    assert repo.received.capability_ref is None
    assert repo.received.kind is SourceKind.workflow


def _service(repo: FakeRepo, workflow_id: str) -> WorkflowAppService:
    service = WorkflowAppService(repo)  # type: ignore[arg-type]

    async def _workflow_for(*args: Any, **kwargs: Any) -> str:
        return workflow_id

    service._workflow_for = _workflow_for  # type: ignore[assignment,method-assign]
    return service


async def _add(
    service: WorkflowAppService, repo: FakeRepo, app_id: str, body: SectionCreate
) -> None:
    """Run the turn far enough to bind the section, then stop.

    `add_section` finishes by rendering the whole app view, which is a different
    read path with its own dependencies — and nothing this test is about.
    """
    try:
        await service.add_section(
            app_id, body, account_id="acct_1", role="member", can_manage=True
        )
    except AttributeError:
        # Only tolerable once the binding has happened — otherwise the fake is
        # short of a method the turn needed BEFORE the part was bound, and
        # swallowing that would let this test pass without testing anything.
        if repo.received is None:
            raise
