"""The notification bell: policy routing, collapsing, and the off switch.

Collapsing is the property that decides whether the bell stays usable — a
workflow failing on a 5-minute schedule must not produce 288 rows a day.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from repkate_backend.modules.notification_service.inbox.policy import (
    InboxConfig,
    NotificationSeverity,
    policy_for,
)
from repkate_backend.modules.notification_service.inbox.service import InboxService
from repkate_backend.modules.notification_service.models import NotificationChannel


class _Row:
    def __init__(self, **kwargs: Any) -> None:
        self.__dict__.update(kwargs)


class _Repo:
    """In-memory stand-in that reproduces the collapse rule the SQL enforces."""

    def __init__(self) -> None:
        self.rows: list[_Row] = []

    async def add_or_collapse(self, **kwargs: Any) -> _Row:
        key = kwargs["collapse_key"]
        if key is not None:
            for row in self.rows:
                if (
                    row.account_id == kwargs["account_id"]
                    and row.collapse_key == key
                    and row.read_at is None
                ):
                    row.occurrence_count += 1
                    row.last_occurred_at = datetime.now(UTC)
                    return row
        row = _Row(occurrence_count=1, read_at=None, last_occurred_at=datetime.now(UTC), **kwargs)
        self.rows.append(row)
        return row


def _service(config: InboxConfig | None = None) -> tuple[InboxService, _Repo]:
    repo = _Repo()
    return InboxService(repo, config), repo  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_repeats_of_one_cause_collapse_into_a_single_row() -> None:
    service, repo = _service()

    for _ in range(5):
        await service.notify(
            account_id="acct_1",
            kind="run.failed",
            title="Invoice sync failed",
            entity_type="workflow",
            entity_id="wf_1",
        )

    assert len(repo.rows) == 1
    assert repo.rows[0].occurrence_count == 5


@pytest.mark.asyncio
async def test_different_entities_stay_separate() -> None:
    service, repo = _service()

    for workflow in ("wf_1", "wf_2"):
        await service.notify(
            account_id="acct_1",
            kind="run.failed",
            title="failed",
            entity_type="workflow",
            entity_id=workflow,
        )

    assert len(repo.rows) == 2


@pytest.mark.asyncio
async def test_a_read_item_does_not_swallow_the_next_occurrence() -> None:
    """Otherwise a problem that recurs after being acknowledged stays silent."""
    service, repo = _service()
    await service.notify(account_id="a", kind="run.failed", title="x", entity_id="wf_1")
    repo.rows[0].read_at = datetime.now(UTC)

    await service.notify(account_id="a", kind="run.failed", title="x", entity_id="wf_1")

    assert len(repo.rows) == 2


@pytest.mark.asyncio
async def test_individually_actionable_items_never_collapse() -> None:
    """Two approvals are two decisions; merging them would lose one."""
    service, repo = _service()

    for _ in range(3):
        await service.notify(
            account_id="a", kind="hitl.approval", title="Approve", entity_id="wf_1"
        )

    assert len(repo.rows) == 3


@pytest.mark.asyncio
async def test_severity_comes_from_policy_not_the_caller() -> None:
    service, repo = _service()

    await service.notify(account_id="a", kind="hitl.otp", title="OTP needed")

    assert repo.rows[0].severity == NotificationSeverity.action_required.value


@pytest.mark.asyncio
async def test_an_unknown_kind_still_lands_in_the_bell() -> None:
    """A new event must not break the run that emitted it."""
    service, repo = _service()

    await service.notify(account_id="a", kind="something.brand.new", title="Hello")

    assert len(repo.rows) == 1
    assert repo.rows[0].severity == NotificationSeverity.failure.value


@pytest.mark.asyncio
async def test_disabling_the_inbox_records_nothing() -> None:
    service, repo = _service(InboxConfig(enabled=False))

    assert await service.notify(account_id="a", kind="run.failed", title="x") is None
    assert repo.rows == []


def test_channels_are_filtered_by_environment() -> None:
    """A policy may name whatsapp while an environment has it switched off."""
    service, _ = _service(InboxConfig(channels=frozenset({NotificationChannel.email})))

    assert service.fanout_channels("hitl.otp") == (NotificationChannel.email,)


def test_unmutable_kinds_are_declared_as_such() -> None:
    assert policy_for("hitl.otp").mutable is False
    assert policy_for("billing.limit_reached").mutable is False
    assert policy_for("run.failed").mutable is True
