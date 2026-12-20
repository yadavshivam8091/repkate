"""The "Needs you" inbox: scoped to one app, phrased for a user, soonest first."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.workflow_app_service.constants import AppStatus
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService

SOON = datetime(2026, 8, 13, 10, 0, tzinfo=UTC)
LATER = datetime(2026, 8, 13, 18, 0, tzinfo=UTC)


class FakeRepo:
    async def get_app(self, app_id: str, account_id: str) -> SimpleNamespace:
        return SimpleNamespace(id=app_id, account_id=account_id, status=AppStatus.active)

    async def list_sections(self, app_id: str) -> list[tuple[SimpleNamespace, str | None]]:
        return [
            (SimpleNamespace(id="pasec_1", name="Filings"), "wf_1"),
            (SimpleNamespace(id="pasec_2", name="Invoices"), "wf_2"),
        ]


class FakeInteractions:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.completed: tuple[str, str, dict[str, Any]] | None = None

    async def list_pending(self, account_id: str) -> list[dict[str, Any]]:
        return self.rows

    async def complete(
        self, interaction_id: str, account_id: str, response: dict[str, Any]
    ) -> None:
        self.completed = (interaction_id, account_id, response)


def _service(interactions: FakeInteractions) -> WorkflowAppService:
    return WorkflowAppService(FakeRepo(), interactions=interactions)  # type: ignore[arg-type]


async def test_only_this_app_s_work_appears() -> None:
    interactions = FakeInteractions(
        [
            {"id": "i1", "kind": "approval", "workflow_id": "wf_1", "prompt": "Send it?"},
            # Another app's workflow entirely — containment is what makes an app
            # safe to open on a phone.
            {"id": "i2", "kind": "approval", "workflow_id": "wf_elsewhere"},
        ]
    )

    items = await _service(interactions).list_inbox("papp_1", account_id="acc_1")

    assert [item.id for item in items] == ["i1"]
    assert items[0].section_name == "Filings"


async def test_machine_types_become_words_and_unknown_ones_are_dropped() -> None:
    interactions = FakeInteractions(
        [
            {"id": "i1", "kind": "otp", "workflow_id": "wf_1"},
            {"id": "i2", "kind": "guided_login", "workflow_id": "wf_2"},
            # Authoring chatter is not this user's problem.
            {"id": "i3", "kind": "compose_workflow", "workflow_id": "wf_1"},
        ]
    )

    items = await _service(interactions).list_inbox("papp_1", account_id="acc_1")

    assert [(item.id, item.kind) for item in items] == [("i1", "code"), ("i2", "sign_in")]
    assert all("interaction" not in item.title.lower() for item in items)


async def test_the_soonest_deadline_wins_and_undated_work_sorts_last() -> None:
    interactions = FakeInteractions(
        [
            {"id": "i1", "kind": "approval", "workflow_id": "wf_1", "expires_at": None},
            {"id": "i2", "kind": "otp", "workflow_id": "wf_1", "expires_at": SOON},
            {"id": "i3", "kind": "approval", "workflow_id": "wf_2", "expires_at": LATER},
        ]
    )

    items = await _service(interactions).list_inbox("papp_1", account_id="acc_1")

    assert [item.id for item in items] == ["i2", "i3", "i1"]


async def test_work_is_the_account_s_not_one_person_s() -> None:
    """E1: an approval must never deadlock on a human who left.

    Pending work is account-scoped — `list_pending` filters by account and
    status, never by user — so anyone in the account can answer it and there is
    nothing to reassign. This test exists to stop that being "improved" into
    per-user filtering, which would reintroduce the deadlock silently.
    """
    interactions = FakeInteractions(
        [
            {
                "id": "i1",
                "kind": "approval",
                "workflow_id": "wf_1",
                # Raised for someone who has since left; nobody else is named.
                "user_id": "usr_departed",
            }
        ]
    )

    items = await _service(interactions).list_inbox("papp_1", account_id="acc_1")

    assert [item.id for item in items] == ["i1"]


async def test_responding_hands_the_answer_to_the_interaction_service() -> None:
    interactions = FakeInteractions([])

    await _service(interactions).respond(
        "papp_1", "i1", {"approved": True}, account_id="acc_1"
    )

    # No resume path of our own: the service that owns the gate resumes the run.
    assert interactions.completed == ("i1", "acc_1", {"approved": True})
