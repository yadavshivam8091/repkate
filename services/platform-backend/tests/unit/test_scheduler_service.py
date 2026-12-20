"""Scheduler domain, concurrency, DST, and outbox tests."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.dialects import postgresql
from tests.fakes import FakeQueue

from repkate_backend.modules.scheduler_service.domain import (
    DueClaimResult,
    DuePlanner,
    Schedule,
    ScheduleConflictError,
    ScheduleCreate,
    ScheduleMisfirePolicy,
    ScheduleMutation,
    ScheduleNotFoundError,
    SchedulerOutbox,
    SchedulerStats,
    ScheduleStatus,
    ScheduleUpdate,
    ScheduleValidationError,
)
from repkate_backend.modules.scheduler_service.service import (
    ScheduleCalculator,
    SchedulerOutboxPublisher,
    SchedulerService,
    due_schedule_query,
    occurrence_idempotency_key,
)
from repkate_backend.shared.messaging.streams import WORKFLOW_INVOCATIONS

NOW = datetime(2026, 1, 1, 12, 5, tzinfo=UTC)


class FakeWorkflowInstallations:
    def __init__(self) -> None:
        self.ids = {"wf_123", "wf_456"}

    async def get_workflow(self, workflow_id: str, account_id: str) -> object:
        if workflow_id not in self.ids:
            raise ScheduleNotFoundError(f"Workflow '{workflow_id}' not found")
        return {"id": workflow_id, "account_id": account_id}


class FakeSchedulerRepository:
    """Lock-serialized fake matching the repository's transaction semantics."""

    def __init__(self) -> None:
        self.now = NOW
        self.rows: dict[str, Schedule] = {}
        self.outbox: dict[str, SchedulerOutbox] = {}
        self._occurrence_keys: set[str] = set()
        self._lock = asyncio.Lock()
        self._outbox_sequence = 0

    async def database_now(self) -> datetime:
        return self.now

    async def create(self, **kwargs: object) -> Schedule:
        row = Schedule(**kwargs)
        row.created_at = self.now
        row.updated_at = self.now
        self.rows[row.id] = row
        return row

    async def get(self, schedule_id: str, account_id: str) -> Schedule | None:
        row = self.rows.get(schedule_id)
        if row is None or row.account_id != account_id:
            return None
        return row

    async def list_schedules(
        self,
        account_id: str,
        *,
        status: ScheduleStatus | None,
        limit: int,
        offset: int,
    ) -> list[Schedule]:
        rows = [row for row in self.rows.values() if row.account_id == account_id]
        if status is not None:
            rows = [row for row in rows if row.status == status]
        return rows[offset : offset + limit]

    async def mutate_locked(
        self,
        schedule_id: str,
        account_id: str,
        mutation: ScheduleMutation,
    ) -> Schedule | None:
        async with self._lock:
            row = await self.get(schedule_id, account_id)
            if row is None:
                return None
            mutation(row, self.now)
            row.updated_at = self.now
            return row

    async def claim_due(self, *, limit: int, planner: DuePlanner) -> DueClaimResult:
        async with self._lock:
            due = sorted(
                (
                    row
                    for row in self.rows.values()
                    if row.status == ScheduleStatus.active
                    and row.next_fire_at is not None
                    and row.next_fire_at <= self.now
                ),
                key=lambda row: (row.next_fire_at or self.now, row.id),
            )[:limit]
            created = 0
            for row in due:
                plan = planner(row, self.now)
                for occurrence in plan.occurrences:
                    key = occurrence_idempotency_key(row.id, occurrence)
                    if key in self._occurrence_keys:
                        continue
                    self._occurrence_keys.add(key)
                    self._outbox_sequence += 1
                    outbox_id = f"sob_{self._outbox_sequence}"
                    outbox = SchedulerOutbox(
                        id=outbox_id,
                        schedule_id=row.id,
                        event_id=f"evt_{self._outbox_sequence}",
                        idempotency_key=key,
                        account_id=row.account_id,
                        workflow_id=row.workflow_id,
                        occurrence_at=occurrence,
                        input_json=row.input_json,
                        available_at=self.now,
                        claimed_by=None,
                        claimed_until=None,
                        attempt_count=0,
                        last_error=None,
                        published_at=None,
                        queue_message_id=None,
                    )
                    outbox.created_at = self.now
                    outbox.updated_at = self.now
                    self.outbox[outbox_id] = outbox
                    created += 1
                row.next_fire_at = plan.next_fire_at
                row.last_fire_at = plan.last_fire_at
                row.updated_at = self.now
            return DueClaimResult(len(due), created)

    async def stats(self) -> SchedulerStats:
        return SchedulerStats(
            active_count=sum(row.status == ScheduleStatus.active for row in self.rows.values()),
            paused_count=sum(row.status == ScheduleStatus.paused for row in self.rows.values()),
            canceled_count=sum(row.status == ScheduleStatus.canceled for row in self.rows.values()),
            pending_outbox_count=sum(row.published_at is None for row in self.outbox.values()),
        )

    async def claim_outbox(
        self,
        *,
        worker_id: str,
        limit: int,
        lease_seconds: int,
    ) -> list[SchedulerOutbox]:
        async with self._lock:
            rows = [
                row
                for row in self.outbox.values()
                if row.published_at is None
                and row.available_at <= self.now
                and (row.claimed_until is None or row.claimed_until <= self.now)
            ][:limit]
            for row in rows:
                row.claimed_by = worker_id
                row.claimed_until = self.now + timedelta(seconds=lease_seconds)
                row.attempt_count += 1
            return rows

    async def mark_outbox_published(
        self,
        outbox_id: str,
        *,
        worker_id: str,
        queue_message_id: str,
    ) -> bool:
        row = self.outbox[outbox_id]
        if row.claimed_by != worker_id or row.published_at is not None:
            return False
        row.published_at = self.now
        row.queue_message_id = queue_message_id
        row.claimed_by = None
        row.claimed_until = None
        return True

    async def mark_outbox_failed(
        self,
        outbox_id: str,
        *,
        worker_id: str,
        error: str,
        retry_delay_seconds: int,
    ) -> bool:
        row = self.outbox[outbox_id]
        if row.claimed_by != worker_id or row.published_at is not None:
            return False
        row.claimed_by = None
        row.claimed_until = None
        row.available_at = self.now + timedelta(seconds=retry_delay_seconds)
        row.last_error = error
        return True

    async def delete_published_outbox(self, *, retention_seconds: int, limit: int) -> int:
        cutoff = self.now - timedelta(seconds=retention_seconds)
        doomed = [
            key
            for key, row in self.outbox.items()
            if row.published_at is not None and row.published_at < cutoff
        ][:limit]
        for key in doomed:
            del self.outbox[key]
        return len(doomed)


@pytest.fixture
def repository() -> FakeSchedulerRepository:
    return FakeSchedulerRepository()


@pytest.fixture
def service(repository: FakeSchedulerRepository) -> SchedulerService:
    return SchedulerService(repository, FakeWorkflowInstallations())


async def _create(
    service: SchedulerService,
    *,
    policy: ScheduleMisfirePolicy = ScheduleMisfirePolicy.fire_once,
    catch_up_limit: int = 1,
) -> str:
    out = await service.create_schedule(
        "acct_123",
        ScheduleCreate(
            workflow_id="wf_123",
            cron_expression="0 * * * *",
            timezone="UTC",
            misfire_policy=policy,
            catch_up_limit=catch_up_limit,
            input_json={"period": "monthly"},
        ),
    )
    return out.id


@pytest.mark.asyncio
async def test_create_get_list_update_pause_resume_cancel(
    service: SchedulerService,
    repository: FakeSchedulerRepository,
) -> None:
    schedule_id = await _create(service)
    created = await service.get_schedule(schedule_id, "acct_123")
    assert created.workflow_id == "wf_123"
    assert created.next_fire_at == datetime(2026, 1, 1, 13, 0, tzinfo=UTC)
    assert [
        row.id
        for row in await service.list_schedules(
            "acct_123", status=ScheduleStatus.active, limit=20, offset=0
        )
    ] == [schedule_id]

    updated = await service.update_schedule(
        schedule_id,
        "acct_123",
        ScheduleUpdate(
            workflow_id="wf_456",
            cron_expression="30 * * * *",
            timezone="UTC",
            input_json=None,
        ),
    )
    assert updated.workflow_id == "wf_456"
    assert updated.next_fire_at == datetime(2026, 1, 1, 12, 30, tzinfo=UTC)
    assert updated.input_json is None

    paused = await service.pause_schedule(schedule_id, "acct_123")
    assert paused.status == ScheduleStatus.paused
    repository.now = datetime(2026, 1, 1, 14, 5, tzinfo=UTC)
    resumed = await service.resume_schedule(schedule_id, "acct_123")
    assert resumed.status == ScheduleStatus.active
    assert resumed.next_fire_at == datetime(2026, 1, 1, 14, 30, tzinfo=UTC)

    canceled = await service.cancel_schedule(schedule_id, "acct_123")
    assert canceled.status == ScheduleStatus.canceled
    assert canceled.next_fire_at is None
    with pytest.raises(ScheduleConflictError):
        await service.resume_schedule(schedule_id, "acct_123")


@pytest.mark.asyncio
async def test_missing_and_invalid_schedules_raise(service: SchedulerService) -> None:
    with pytest.raises(ScheduleNotFoundError):
        await service.get_schedule("sch_missing", "acct_123")
    with pytest.raises(ScheduleValidationError):
        await service.create_schedule(
            "acct_123",
            ScheduleCreate(
                workflow_id="wf_123",
                cron_expression="not cron",
            ),
        )


@pytest.mark.parametrize(
    ("policy", "catch_up_limit", "expected_hours"),
    [
        (ScheduleMisfirePolicy.skip, 1, []),
        (ScheduleMisfirePolicy.fire_once, 1, [9]),
        (ScheduleMisfirePolicy.catch_up, 2, [9, 10]),
    ],
)
@pytest.mark.asyncio
async def test_misfire_policies_are_bounded(
    service: SchedulerService,
    repository: FakeSchedulerRepository,
    policy: ScheduleMisfirePolicy,
    catch_up_limit: int,
    expected_hours: list[int],
) -> None:
    schedule_id = await _create(
        service,
        policy=policy,
        catch_up_limit=catch_up_limit,
    )
    repository.rows[schedule_id].next_fire_at = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    result = await service.process_due_schedules(limit=10)

    assert result.schedules_claimed == 1
    occurrences = [row.occurrence_at.hour for row in repository.outbox.values()]
    assert occurrences == expected_hours
    assert repository.rows[schedule_id].next_fire_at == datetime(2026, 1, 1, 13, 0, tzinfo=UTC)


@pytest.mark.asyncio
async def test_multi_worker_claiming_creates_one_occurrence(
    service: SchedulerService,
    repository: FakeSchedulerRepository,
) -> None:
    schedule_id = await _create(service)
    repository.rows[schedule_id].next_fire_at = NOW - timedelta(minutes=5)

    first, second = await asyncio.gather(
        service.process_due_schedules(limit=10),
        service.process_due_schedules(limit=10),
    )

    assert first.schedules_claimed + second.schedules_claimed == 1
    assert len(repository.outbox) == 1


@pytest.mark.asyncio
async def test_pause_and_cancel_linearize_with_claims(
    service: SchedulerService,
    repository: FakeSchedulerRepository,
) -> None:
    paused_id = await _create(service)
    repository.rows[paused_id].next_fire_at = NOW - timedelta(minutes=5)
    await service.pause_schedule(paused_id, "acct_123")
    skipped = await service.process_due_schedules(limit=10)
    assert skipped.schedules_claimed == 0

    claimed_id = await _create(service)
    repository.rows[claimed_id].next_fire_at = NOW - timedelta(minutes=5)
    claimed = await service.process_due_schedules(limit=10)
    await service.cancel_schedule(claimed_id, "acct_123")
    assert claimed.occurrences_created == 1
    assert any(row.schedule_id == claimed_id for row in repository.outbox.values())


def test_dst_spring_gap_is_skipped_and_fall_overlap_fires_once() -> None:
    calculator = ScheduleCalculator()
    spring = calculator.next_after(
        "30 2 * * *",
        "America/New_York",
        datetime(2026, 3, 7, 8, 0, tzinfo=UTC),
    )
    assert spring == datetime(2026, 3, 9, 6, 30, tzinfo=UTC)

    first_fall = calculator.next_after(
        "30 1 * * *",
        "America/New_York",
        datetime(2026, 10, 31, 6, 0, tzinfo=UTC),
    )
    assert first_fall == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    after_fall = calculator.next_after(
        "30 1 * * *",
        "America/New_York",
        first_fall,
    )
    assert after_fall == datetime(2026, 11, 2, 6, 30, tzinfo=UTC)


def test_due_query_uses_skip_locked_and_polling_index_exists() -> None:
    sql = str(due_schedule_query(NOW, 100).compile(dialect=postgresql.dialect())).upper()
    assert "FOR UPDATE SKIP LOCKED" in sql
    assert "ORDER BY SCHEDULE.NEXT_FIRE_AT, SCHEDULE.ID" in sql
    assert "IX_SCHEDULE_DUE_ACTIVE" in {index.name.upper() for index in Schedule.__table__.indexes}


@pytest.mark.asyncio
async def test_outbox_retry_reuses_occurrence_idempotency_key(
    service: SchedulerService,
    repository: FakeSchedulerRepository,
) -> None:
    schedule_id = await _create(service)
    repository.rows[schedule_id].next_fire_at = NOW - timedelta(minutes=5)
    await service.process_due_schedules(limit=10)
    outbox = next(iter(repository.outbox.values()))
    original_key = outbox.idempotency_key
    queue = FakeQueue()
    publisher = SchedulerOutboxPublisher(
        repository,
        queue,
        worker_id="schpub_test",
    )

    queue.raise_on_publish = RuntimeError("broker unavailable")
    failed = await publisher.run_once(limit=10)
    assert failed.failed == 1
    assert outbox.published_at is None

    queue.raise_on_publish = None
    repository.now += timedelta(minutes=10)
    succeeded = await publisher.run_once(limit=10)
    assert succeeded.published == 1
    assert outbox.idempotency_key == original_key
    assert queue.published[0][0] == WORKFLOW_INVOCATIONS
    assert queue.published[0][1]["idempotencyKey"] == original_key


class _FakeRunTrigger:
    """Records RunTriggerPort calls (the execution layer's trigger_run)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def trigger_run(
        self,
        *,
        account_id: str,
        workflow_id: str,
        input_json: dict[str, object] | None,
        trigger_source: str,
        idempotency_key: str,
    ) -> str:
        self.calls.append(
            {
                "account_id": account_id,
                "workflow_id": workflow_id,
                "trigger_source": trigger_source,
                "idempotency_key": idempotency_key,
            }
        )
        return f"cmd-{idempotency_key}"


@pytest.mark.asyncio
async def test_outbox_enqueues_run_trigger_when_wired(
    service: SchedulerService,
    repository: FakeSchedulerRepository,
) -> None:
    """With a RunTriggerPort wired, a fired schedule enqueues a version-pinned run
    (trigger_source='schedule', outbox idempotency key) instead of the legacy message."""
    schedule_id = await _create(service)
    repository.rows[schedule_id].next_fire_at = NOW - timedelta(minutes=5)
    await service.process_due_schedules(limit=10)
    outbox = next(iter(repository.outbox.values()))

    run_trigger = _FakeRunTrigger()
    queue = FakeQueue()
    publisher = SchedulerOutboxPublisher(
        repository, queue, run_trigger=run_trigger, worker_id="schpub_test"
    )

    result = await publisher.run_once(limit=10)

    assert result.published == 1
    assert len(run_trigger.calls) == 1
    call = run_trigger.calls[0]
    assert call["workflow_id"] == outbox.workflow_id
    assert call["trigger_source"] == "schedule"
    assert call["idempotency_key"] == outbox.idempotency_key
    assert outbox.published_at is not None
    # legacy stream not used when run_trigger is wired
    assert queue.published == []


@pytest.mark.asyncio
async def test_status_returns_counts_not_embedded_schedule_rows(
    service: SchedulerService,
) -> None:
    await _create(service)
    status = await service.get_status()
    assert status.backend == "postgresql_outbox"
    assert status.active_count == 1
    assert status.pending_outbox_count == 0
    assert "schedules" not in status.model_dump()
