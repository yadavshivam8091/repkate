from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

import pytest

from repkate_backend.modules.workflow_service.interactions import (
    UserInteractionCreate,
    UserInteractionStatus,
    UserInteractionType,
)
from repkate_backend.modules.workflow_service.interactions.user_interaction_models import (
    UserInteraction,
)
from repkate_backend.modules.workflow_service.interactions.user_interaction_repository import (
    UserInteractionRepository,
)
from repkate_backend.modules.workflow_service.interactions.user_interaction_schemas import (
    UserInteractionComplete,
)
from repkate_backend.modules.workflow_service.interactions.user_interaction_service import (
    UserInteractionService,
)


class FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[str, UserInteraction] = {}

    async def create(self, interaction: UserInteraction) -> UserInteraction:
        now = datetime.now(UTC)
        interaction.created_at = now
        interaction.updated_at = now
        self.rows[interaction.id] = interaction
        return interaction

    async def get(self, interaction_id: str, account_id: str) -> UserInteraction | None:
        row = self.rows.get(interaction_id)
        return row if row is not None and row.account_id == account_id else None

    async def list_pending(self, account_id: str) -> list[UserInteraction]:
        return [
            row
            for row in self.rows.values()
            if row.account_id == account_id and row.status == UserInteractionStatus.pending
        ]

    async def complete(
        self,
        interaction: UserInteraction,
        *,
        response_json: dict[str, object],
        completed_at: datetime,
    ) -> UserInteraction:
        interaction.status = UserInteractionStatus.completed
        interaction.response_json = response_json
        interaction.completed_at = completed_at
        return interaction

    async def get_by_interaction_key(self, interaction_key: str) -> UserInteraction | None:
        for row in self.rows.values():
            if row.interaction_key == interaction_key:
                return row
        return None


class FakeRunLifecycle:
    def __init__(self) -> None:
        self.waiting: list[str] = []
        self.resumed: list[str] = []

    async def mark_waiting_for_gate(self, run_id: str) -> None:
        self.waiting.append(run_id)

    async def mark_resumed_from_gate(self, run_id: str) -> None:
        self.resumed.append(run_id)


def make_service() -> UserInteractionService:
    return UserInteractionService(cast(UserInteractionRepository, FakeRepository()))


class FakeGateAnswerPublisher:
    def __init__(self, *, raises: bool = False) -> None:
        self.calls: list[dict[str, object]] = []
        self._raises = raises

    async def publish_gate_answer(
        self, *, run_id: str, gate_id: str, value: dict[str, object], interaction_id: str
    ) -> None:
        if self._raises:
            raise RuntimeError("boom")
        self.calls.append(
            {
                "run_id": run_id,
                "gate_id": gate_id,
                "value": value,
                "interaction_id": interaction_id,
            }
        )


async def _seed_runtime_gate(repository: FakeRepository) -> UserInteraction:
    row = UserInteraction(
        id="actn_gate_1",
        account_id="acct_123",
        user_id=None,
        interaction_type=UserInteractionType.approval,
        source_ref="run_1.gate_1",
        run_id="run_1",
        op_id="gate_1",
        status=UserInteractionStatus.pending,
        prompt_json={"question": "Send report?"},
        side_effecting=False,
    )
    return await repository.create(row)


@pytest.mark.asyncio
async def test_completing_a_runtime_gate_publishes_the_answer() -> None:
    repository = FakeRepository()
    publisher = FakeGateAnswerPublisher()
    service = UserInteractionService(
        cast(UserInteractionRepository, repository), gate_answers=publisher
    )
    row = await _seed_runtime_gate(repository)

    await service.complete_action(
        row.id, "acct_123", UserInteractionComplete(response_json={"approved": True})
    )

    assert publisher.calls == [
        {
            "run_id": "run_1",
            "gate_id": "gate_1",
            "value": {"approved": True},
            "interaction_id": row.id,
        }
    ]


@pytest.mark.asyncio
async def test_creating_a_runtime_interaction_marks_run_waiting() -> None:
    """The run just parked at this gate → flip it to waiting_approval so the
    dispatch-timeout sweep spares it."""
    from repkate_backend.modules.workflow_service.interactions.user_interaction_schemas import (
        RuntimeInteractionCreate,
    )

    repository = FakeRepository()
    lifecycle = FakeRunLifecycle()
    service = UserInteractionService(
        cast(UserInteractionRepository, repository), run_lifecycle=lifecycle
    )

    await service.create_runtime_interaction(
        "acct_123",
        "run_1",
        RuntimeInteractionCreate(
            interaction_key="run_1:ask_for_approval",
            run_id="run_1",
            workflow_id="wf_1",
            op_id="ask_for_approval",
            step_id="ask_for_approval",
            kind="approval",
        ),
    )

    assert lifecycle.waiting == ["run_1"]
    assert lifecycle.resumed == []


@pytest.mark.asyncio
async def test_answering_a_runtime_gate_marks_run_resumed() -> None:
    repository = FakeRepository()
    lifecycle = FakeRunLifecycle()
    service = UserInteractionService(
        cast(UserInteractionRepository, repository), run_lifecycle=lifecycle
    )
    row = await _seed_runtime_gate(repository)

    await service.complete_action(
        row.id, "acct_123", UserInteractionComplete(response_json={"approved": True})
    )

    assert lifecycle.resumed == ["run_1"]


@pytest.mark.asyncio
async def test_completing_a_platform_action_does_not_touch_run_status() -> None:
    """No run behind it — nothing to flip."""
    service = make_service()
    lifecycle = FakeRunLifecycle()
    service.set_run_gate_lifecycle(lifecycle)
    created = await service.create_pending_action(
        "acct_123",
        "usr_123",
        UserInteractionCreate(
            interaction_type=UserInteractionType.approval,
            source_ref="run_123.send_email",
            prompt_json={"q": "?"},
        ),
    )

    await service.complete_action(
        created.id, "acct_123", UserInteractionComplete(response_json={"approved": True})
    )

    assert lifecycle.resumed == []


@pytest.mark.asyncio
async def test_completing_a_platform_pending_action_does_not_publish() -> None:
    """No run_id/op_id behind it — there is no container to notify."""
    service = make_service()
    publisher = FakeGateAnswerPublisher()
    service.set_gate_answer_publisher(publisher)
    created = await service.create_pending_action(
        "acct_123",
        "usr_123",
        UserInteractionCreate(
            interaction_type=UserInteractionType.approval,
            source_ref="run_123.send_email",
            prompt_json={"question": "Send report?"},
        ),
    )

    await service.complete_action(
        created.id, "acct_123", UserInteractionComplete(response_json={"approved": True})
    )

    assert publisher.calls == []


@pytest.mark.asyncio
async def test_publish_failure_does_not_undo_the_completion() -> None:
    repository = FakeRepository()
    publisher = FakeGateAnswerPublisher(raises=True)
    service = UserInteractionService(
        cast(UserInteractionRepository, repository), gate_answers=publisher
    )
    row = await _seed_runtime_gate(repository)

    completed = await service.complete_action(
        row.id, "acct_123", UserInteractionComplete(response_json={"approved": True})
    )

    assert completed.status == UserInteractionStatus.completed


class TestMailboxGateAnswerPublisher:
    """The publisher writes the answer straight to the DBOS mailbox (destination =
    run_id, topic = gate_id, keyed once per interaction). The serial runtime's
    parked run picks it up directly — no command-stream relay or nudge."""

    def test_system_database_url_strips_async_driver(self) -> None:
        from repkate_backend.modules.workflow_service.interactions.gate_answer_publisher import (
            dbos_system_database_url,
        )

        assert (
            dbos_system_database_url("postgresql+asyncpg://u:p@localhost:5432/repkate")
            == "postgresql://u:p@localhost:5432/repkate"
        )

    @pytest.mark.asyncio
    async def test_writes_answer_to_the_mailbox(self) -> None:
        from repkate_backend.modules.workflow_service.interactions.gate_answer_publisher import (
            MailboxGateAnswerPublisher,
        )

        class FakeClient:
            def __init__(self) -> None:
                self.calls: list[tuple[object, ...]] = []

            async def send_async(
                self,
                destination_id: str,
                message: object,
                topic: str | None = None,
                idempotency_key: str | None = None,
            ) -> None:
                self.calls.append((destination_id, message, topic, idempotency_key))

        publisher = MailboxGateAnswerPublisher(
            database_url="postgresql+asyncpg://u:p@localhost/db"
        )
        fake = FakeClient()
        publisher._client = fake  # type: ignore[assignment]

        await publisher.publish_gate_answer(
            run_id="run_1",
            gate_id="ask_for_approval",
            value={"approved": True},
            interaction_id="actn_1",
        )

        assert fake.calls == [
            ("run_1", {"approved": True}, "ask_for_approval", "gate_answer:actn_1")
        ]


@pytest.mark.asyncio
async def test_user_interaction_is_account_scoped_and_idempotently_completed() -> None:
    service = make_service()
    created = await service.create_pending_action(
        "acct_123",
        "usr_123",
        UserInteractionCreate(
            interaction_type=UserInteractionType.approval,
            source_ref="run_123.send_email",
            prompt_json={"question": "Send report?"},
        ),
    )

    pending = await service.list_pending("acct_123")
    completed = await service.complete_action(
        created.id,
        "acct_123",
        UserInteractionComplete(response_json={"approved": True}),
    )
    repeated = await service.complete_action(
        created.id,
        "acct_123",
        UserInteractionComplete(response_json={"approved": False}),
    )

    assert [row.id for row in pending] == [created.id]
    assert completed.status == UserInteractionStatus.completed
    assert completed.response_json == {"approved": True}
    assert repeated.response_json == {"approved": True}
    with pytest.raises(ValueError, match="not found"):
        await service.get_action(created.id, "acct_other")
