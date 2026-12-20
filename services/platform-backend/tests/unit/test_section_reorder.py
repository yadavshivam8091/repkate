"""Moving a section.

Setting `position` alone was never a reorder: it numbered one section and left
the one it displaced on the same number, and duplicate positions fall through to
the `created_at` tiebreak — so the move either did nothing or landed somewhere
nobody asked for. These tests pin that the whole list gets renumbered.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_app_service.exceptions import SectionNotFoundError
from repkate_backend.modules.workflow_app_service.schemas import SectionUpdate
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService

BASE = datetime(2026, 8, 1, tzinfo=UTC)


class FakeRepo:
    """Reimplements `reorder_section`'s contract over a list, so the test pins
    the BEHAVIOUR the service depends on rather than the SQL."""

    def __init__(self, names: list[str]) -> None:
        self.sections = [
            SimpleNamespace(
                id=f"pasec_{index}",
                name=name,
                icon=None,
                position=index,
                created_at=BASE + timedelta(minutes=index),
            )
            for index, name in enumerate(names)
        ]

    async def get_app(self, app_id: str, account_id: str) -> Any:
        return SimpleNamespace(id=app_id, account_id=account_id, name="App")

    async def list_sections(self, app_id: str) -> list[tuple[Any, str | None]]:
        ordered = sorted(self.sections, key=lambda s: (s.position, s.created_at))
        return [(section, "wf_1") for section in ordered]

    async def reorder_section(self, section_id: str, app_id: str, to: int) -> bool:
        ordered = sorted(self.sections, key=lambda s: (s.position, s.created_at))
        moving = next((s for s in ordered if s.id == section_id), None)
        if moving is None:
            return False
        ordered.remove(moving)
        ordered.insert(max(0, min(to, len(ordered))), moving)
        for index, section in enumerate(ordered):
            section.position = index
        return True

    async def update_section(self, section_id: str, app_id: str, **values: Any) -> Any:
        section = next((s for s in self.sections if s.id == section_id), None)
        if section is None:
            return None
        for key, value in values.items():
            if value is not None:
                setattr(section, key, value)
        return section

    def order(self) -> list[str]:
        return [s.name for s in sorted(self.sections, key=lambda s: (s.position, s.created_at))]

    def positions(self) -> list[int]:
        return sorted(s.position for s in self.sections)


def _service(repo: FakeRepo) -> WorkflowAppService:
    return WorkflowAppService(repo)  # type: ignore[arg-type]


async def test_moving_a_section_up_renumbers_every_section() -> None:
    repo = FakeRepo(["Bills", "GST", "Ledger"])

    await _service(repo).update_section(
        "papp_1", "pasec_1", SectionUpdate(position=0), account_id="acct_1"
    )

    assert repo.order() == ["GST", "Bills", "Ledger"]
    # The bug: two sections on the same number, order left to created_at.
    assert repo.positions() == [0, 1, 2]


async def test_moving_a_section_down_lands_where_asked() -> None:
    repo = FakeRepo(["Bills", "GST", "Ledger"])

    await _service(repo).update_section(
        "papp_1", "pasec_0", SectionUpdate(position=2), account_id="acct_1"
    )

    assert repo.order() == ["GST", "Ledger", "Bills"]
    assert repo.positions() == [0, 1, 2]


async def test_a_position_past_the_end_means_last() -> None:
    """A stale page asking for 7 of 3 means "last", which is what the person
    looking at that page intended."""
    repo = FakeRepo(["Bills", "GST", "Ledger"])

    await _service(repo).update_section(
        "papp_1", "pasec_0", SectionUpdate(position=99), account_id="acct_1"
    )

    assert repo.order() == ["GST", "Ledger", "Bills"]


async def test_moving_a_section_to_where_it_already_is_changes_nothing() -> None:
    repo = FakeRepo(["Bills", "GST", "Ledger"])

    await _service(repo).update_section(
        "papp_1", "pasec_1", SectionUpdate(position=1), account_id="acct_1"
    )

    assert repo.order() == ["Bills", "GST", "Ledger"]
    assert repo.positions() == [0, 1, 2]


async def test_a_rename_leaves_the_order_alone() -> None:
    repo = FakeRepo(["Bills", "GST", "Ledger"])

    await _service(repo).update_section(
        "papp_1", "pasec_1", SectionUpdate(name="GST checks"), account_id="acct_1"
    )

    assert repo.order() == ["Bills", "GST checks", "Ledger"]
    assert repo.positions() == [0, 1, 2]


async def test_moving_a_section_that_is_not_there_is_refused() -> None:
    repo = FakeRepo(["Bills"])

    with pytest.raises(SectionNotFoundError):
        await _service(repo).update_section(
            "papp_1", "pasec_nope", SectionUpdate(position=0), account_id="acct_1"
        )
