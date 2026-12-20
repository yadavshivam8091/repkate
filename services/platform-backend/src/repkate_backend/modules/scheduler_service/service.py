"""Scheduler behavior: cron math, persistence, domain service, outbox, worker loops. Every "does something" piece of the scheduler, in dependency order — cron"""


from __future__ import annotations

import asyncio
import contextlib
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import Select, delete, func, or_, select, update
from sqlalchemy.engine import CursorResult

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseRepository, BaseService
from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.definition.exceptions import WorkflowNotFoundError
from repkate_backend.modules.workflow_service.definition.models import Workflow
from repkate_backend.modules.workflow_service.definition.repositories import WorkflowRepository
from repkate_backend.shared.messaging.messages import WorkflowInvocationRequested
from repkate_backend.shared.messaging.ports import QueuePort
from repkate_backend.shared.messaging.streams import WORKFLOW_INVOCATIONS

from .domain import (
    DueBatchOut,
    DueClaimResult,
    DuePlanner,
    OutboxPublishBatchOut,
    RunTriggerPort,
    Schedule,
    ScheduleAdvancePlan,
    ScheduleConflictError,
    ScheduleCreate,
    ScheduleMisfirePolicy,
    ScheduleMutation,
    ScheduleNotFoundError,
    ScheduleOut,
    SchedulerOutbox,
    SchedulerRepositoryPort,
    SchedulerStats,
    SchedulerStatusOut,
    ScheduleStatus,
    ScheduleUpdate,
    ScheduleValidationError,
    WorkflowReadPort,
)

log = get_logger(__name__)

# ─────────────────────────────────────────────────────────────
# Cron occurrence calculation (explicit DST semantics)
# ─────────────────────────────────────────────────────────────

class ScheduleCalculationError(ValueError):
    """Raised when a cron expression or IANA timezone cannot be evaluated."""


class ScheduleCalculator:
    """Calculate strict-next UTC occurrences from five-field cron expressions.

    Non-existent spring-forward wall times are skipped. Ambiguous fall-back
    wall times fire once at the first occurrence (``fold=0``).
    """

    _MAX_DST_SKIPS = 8

    def validate(self, cron_expression: str, timezone_name: str) -> None:
        """Validate syntax and ensure at least one future occurrence exists."""
        self.next_after(cron_expression, timezone_name, datetime.now(UTC))

    def next_after(
        self,
        cron_expression: str,
        timezone_name: str,
        after: datetime,
    ) -> datetime:
        """Return the first valid occurrence strictly after ``after`` in UTC."""
        if after.tzinfo is None or after.utcoffset() is None:
            raise ScheduleCalculationError("after must be timezone-aware")

        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ScheduleCalculationError(f"Unknown IANA timezone: {timezone_name!r}") from exc

        # APScheduler 4's CronTrigger treats ``start_time`` as inclusive and can
        # preserve its microseconds when the wall-clock fields already match.
        # Five-field cron has one-minute precision, so advance one real second
        # in UTC before converting to local time.
        start_time = (
            (after.astimezone(UTC) + timedelta(seconds=1))
            .astimezone(timezone)
            .replace(microsecond=0)
        )
        try:
            trigger = CronTrigger.from_crontab(
                cron_expression,
                start_time=start_time,
                timezone=timezone,
            )
        except (TypeError, ValueError) as exc:
            raise ScheduleCalculationError(
                f"Invalid five-field cron expression: {cron_expression!r}"
            ) from exc

        for _ in range(self._MAX_DST_SKIPS):
            candidate = trigger.next()
            if candidate is None:
                break
            if candidate.fold == 1:
                continue
            if not _is_existing_wall_time(candidate, timezone):
                continue
            return candidate.astimezone(UTC)

        raise ScheduleCalculationError(
            f"Cron expression has no valid future occurrence: {cron_expression!r}"
        )


def _is_existing_wall_time(candidate: datetime, timezone: ZoneInfo) -> bool:
    """Return whether ``candidate`` survives a UTC round trip unchanged."""
    round_trip = candidate.astimezone(UTC).astimezone(timezone)
    return (
        round_trip.replace(tzinfo=None) == candidate.replace(tzinfo=None)
        and round_trip.fold == candidate.fold
    )


# ─────────────────────────────────────────────────────────────
# Workflow existence check (WorkflowReadPort)
# ─────────────────────────────────────────────────────────────

class WorkflowReader(BaseService):
    def __init__(self, workflows: WorkflowRepository) -> None:
        self._workflows = workflows

    async def get_workflow(self, workflow_id: str, account_id: str) -> Workflow:
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            raise WorkflowNotFoundError(f"Workflow '{workflow_id}' not found")
        return workflow


# ─────────────────────────────────────────────────────────────
# PostgreSQL persistence: due claiming + transactional outbox
# ─────────────────────────────────────────────────────────────

def due_schedule_query(now: datetime, limit: int) -> Select[tuple[Schedule]]:
    """Build the bounded multi-worker due-row claim query."""
    return (
        select(Schedule)
        .where(
            Schedule.status == ScheduleStatus.active,
            Schedule.next_fire_at.isnot(None),
            Schedule.next_fire_at <= now,
        )
        .order_by(Schedule.next_fire_at, Schedule.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )


class SchedulerRepository(BaseRepository):
    """Own schedule and scheduler-outbox database transactions."""

    async def database_now(self) -> datetime:
        async with self._session_factory() as session:
            return _as_utc(await session.scalar(select(func.now())))

    async def create(self, **kwargs: Any) -> Schedule:
        async with self._session_factory() as session:
            row = Schedule(**kwargs)
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row

    async def get(self, schedule_id: str, account_id: str) -> Schedule | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Schedule).where(
                    Schedule.id == schedule_id,
                    Schedule.account_id == account_id,
                )
            )
            return result.scalar_one_or_none()

    async def list_schedules(
        self,
        account_id: str,
        *,
        status: ScheduleStatus | None,
        limit: int,
        offset: int,
    ) -> list[Schedule]:
        query = (
            select(Schedule)
            .where(Schedule.account_id == account_id)
            .order_by(Schedule.created_at.desc(), Schedule.id)
            .limit(limit)
            .offset(offset)
        )
        if status is not None:
            query = query.where(Schedule.status == status)
        async with self._session_factory() as session:
            result = await session.execute(query)
            return list(result.scalars().all())

    async def mutate_locked(
        self,
        schedule_id: str,
        account_id: str,
        mutation: ScheduleMutation,
    ) -> Schedule | None:
        async with self._session_factory() as session, session.begin():
            now = _as_utc(await session.scalar(select(func.now())))
            result = await session.execute(
                select(Schedule)
                .where(
                    Schedule.id == schedule_id,
                    Schedule.account_id == account_id,
                )
                .with_for_update()
            )
            row = result.scalar_one_or_none()
            if row is None:
                return None
            mutation(row, now)
            await session.flush()
            await session.refresh(row)
            return row

    async def claim_due(self, *, limit: int, planner: DuePlanner) -> DueClaimResult:
        async with self._session_factory() as session, session.begin():
            now = _as_utc(await session.scalar(select(func.now())))
            result = await session.execute(due_schedule_query(now, limit))
            schedules = list(result.scalars().all())
            occurrence_count = 0

            for schedule in schedules:
                plan = planner(schedule, now)
                for occurrence in plan.occurrences:
                    idempotency_key = occurrence_idempotency_key(schedule.id, occurrence)
                    session.add(
                        SchedulerOutbox(
                            id=new_id("scheduler_outbox"),
                            schedule_id=schedule.id,
                            event_id=new_id("event"),
                            idempotency_key=idempotency_key,
                            account_id=schedule.account_id,
                            workflow_id=schedule.workflow_id,
                            occurrence_at=occurrence,
                            input_json=schedule.input_json,
                            available_at=now,
                        )
                    )
                    occurrence_count += 1

                schedule.next_fire_at = plan.next_fire_at
                schedule.last_fire_at = plan.last_fire_at

            await session.flush()
            return DueClaimResult(
                schedules_claimed=len(schedules),
                occurrences_created=occurrence_count,
            )

    async def stats(self) -> SchedulerStats:
        async with self._session_factory() as session:
            status_rows = await session.execute(
                select(Schedule.status, func.count(Schedule.id)).group_by(Schedule.status)
            )
            counts: dict[ScheduleStatus, int] = {}
            for status, count in status_rows.all():
                counts[status] = int(count)
            pending = await session.scalar(
                select(func.count(SchedulerOutbox.id)).where(SchedulerOutbox.published_at.is_(None))
            )
            return SchedulerStats(
                active_count=int(counts.get(ScheduleStatus.active, 0)),
                paused_count=int(counts.get(ScheduleStatus.paused, 0)),
                canceled_count=int(counts.get(ScheduleStatus.canceled, 0)),
                pending_outbox_count=int(pending or 0),
            )

    async def claim_outbox(
        self,
        *,
        worker_id: str,
        limit: int,
        lease_seconds: int,
    ) -> list[SchedulerOutbox]:
        async with self._session_factory() as session, session.begin():
            now = _as_utc(await session.scalar(select(func.now())))
            result = await session.execute(
                select(SchedulerOutbox)
                .where(
                    SchedulerOutbox.published_at.is_(None),
                    SchedulerOutbox.available_at <= now,
                    or_(
                        SchedulerOutbox.claimed_until.is_(None),
                        SchedulerOutbox.claimed_until <= now,
                    ),
                )
                .order_by(SchedulerOutbox.available_at, SchedulerOutbox.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            rows = list(result.scalars().all())
            claimed_until = now + timedelta(seconds=lease_seconds)
            for row in rows:
                row.claimed_by = worker_id
                row.claimed_until = claimed_until
                row.attempt_count += 1
            await session.flush()
            return rows

    async def mark_outbox_published(
        self,
        outbox_id: str,
        *,
        worker_id: str,
        queue_message_id: str,
    ) -> bool:
        async with self._session_factory() as session, session.begin():
            now = _as_utc(await session.scalar(select(func.now())))
            result = await session.execute(
                update(SchedulerOutbox)
                .where(
                    SchedulerOutbox.id == outbox_id,
                    SchedulerOutbox.claimed_by == worker_id,
                    SchedulerOutbox.published_at.is_(None),
                )
                .values(
                    published_at=now,
                    queue_message_id=queue_message_id,
                    claimed_by=None,
                    claimed_until=None,
                    last_error=None,
                )
            )
            return bool(cast(CursorResult[Any], result).rowcount)

    async def mark_outbox_failed(
        self,
        outbox_id: str,
        *,
        worker_id: str,
        error: str,
        retry_delay_seconds: int,
    ) -> bool:
        async with self._session_factory() as session, session.begin():
            now = _as_utc(await session.scalar(select(func.now())))
            result = await session.execute(
                update(SchedulerOutbox)
                .where(
                    SchedulerOutbox.id == outbox_id,
                    SchedulerOutbox.claimed_by == worker_id,
                    SchedulerOutbox.published_at.is_(None),
                )
                .values(
                    available_at=now + timedelta(seconds=retry_delay_seconds),
                    claimed_by=None,
                    claimed_until=None,
                    last_error=error[:4000],
                )
            )
            return bool(cast(CursorResult[Any], result).rowcount)

    async def delete_schedule(self, schedule_id: str, account_id: str) -> bool:
        """Hard-delete one schedule row. Returns True if a row was deleted."""
        async with self._session_factory() as session, session.begin():
            result = await session.execute(
                delete(Schedule).where(
                    Schedule.id == schedule_id,
                    Schedule.account_id == account_id,
                )
            )
            return bool(cast(CursorResult[Any], result).rowcount)

    async def delete_published_outbox(self, *, retention_seconds: int, limit: int) -> int:
        """Prune delivered outbox rows older than the retention window (bounded).

        Uses the partial ``published_at`` index; ``LIMIT`` keeps each prune cheap and
        self-limiting, so it can run on the publish cadence without spikes.
        """
        async with self._session_factory() as session, session.begin():
            now = _as_utc(await session.scalar(select(func.now())))
            cutoff = now - timedelta(seconds=retention_seconds)
            doomed = (
                select(SchedulerOutbox.id)
                .where(
                    SchedulerOutbox.published_at.is_not(None),
                    SchedulerOutbox.published_at < cutoff,
                )
                .limit(limit)
            )
            result = await session.execute(
                delete(SchedulerOutbox).where(SchedulerOutbox.id.in_(doomed))
            )
            return int(cast(CursorResult[Any], result).rowcount or 0)


def occurrence_idempotency_key(schedule_id: str, occurrence_at: datetime) -> str:
    """Return the stable compact identity for one intended occurrence."""
    return f"sched:{schedule_id}:{int(occurrence_at.timestamp())}"


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        raise RuntimeError("Database did not return current time")
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


# ─────────────────────────────────────────────────────────────
# Domain service
# ─────────────────────────────────────────────────────────────

class SchedulerService(BaseService):
    """Own durable schedule state and trigger occurrence creation."""

    def __init__(
        self,
        repository: SchedulerRepositoryPort,
        workflows: WorkflowReadPort,
        calculator: ScheduleCalculator | None = None,
        *,
        backend_name: str = "postgresql_outbox",
    ) -> None:
        self._repository = repository
        self._workflows = workflows
        self._calculator = calculator or ScheduleCalculator()
        self._backend_name = backend_name

    async def get_status(self) -> SchedulerStatusOut:
        stats = await self._repository.stats()
        return SchedulerStatusOut(
            backend=self._backend_name,
            active_count=stats.active_count,
            paused_count=stats.paused_count,
            canceled_count=stats.canceled_count,
            pending_outbox_count=stats.pending_outbox_count,
        )

    async def create_schedule(
        self,
        account_id: str,
        request: ScheduleCreate,
    ) -> ScheduleOut:
        await self._workflows.get_workflow(
            request.workflow_id,
            account_id,
        )
        now = await self._repository.database_now()
        next_fire_at = self._next_after(
            request.cron_expression,
            request.timezone,
            now,
        )
        row = await self._repository.create(
            id=new_id("schedule"),
            account_id=account_id,
            workflow_id=request.workflow_id,
            cron_expression=request.cron_expression,
            timezone=request.timezone,
            next_fire_at=next_fire_at,
            last_fire_at=None,
            misfire_policy=request.misfire_policy,
            catch_up_limit=request.catch_up_limit,
            status=ScheduleStatus.active,
            input_json=request.input_json,
        )
        return ScheduleOut.model_validate(row)

    async def get_schedule(self, schedule_id: str, account_id: str) -> ScheduleOut:
        row = await self._repository.get(schedule_id, account_id)
        if row is None:
            raise ScheduleNotFoundError(f"Schedule '{schedule_id}' not found")
        return ScheduleOut.model_validate(row)

    async def list_schedules(
        self,
        account_id: str,
        *,
        status: ScheduleStatus | None,
        limit: int,
        offset: int,
    ) -> list[ScheduleOut]:
        rows = await self._repository.list_schedules(
            account_id,
            status=status,
            limit=limit,
            offset=offset,
        )
        return [ScheduleOut.model_validate(row) for row in rows]

    async def update_schedule(
        self,
        schedule_id: str,
        account_id: str,
        request: ScheduleUpdate,
    ) -> ScheduleOut:
        updates = request.model_dump(exclude_unset=True)
        target_id = updates.get("workflow_id")
        if isinstance(target_id, str):
            await self._workflows.get_workflow(target_id, account_id)

        def mutation(row: Schedule, now: datetime) -> None:
            self._ensure_mutable(row)
            cron_changed = "cron_expression" in updates
            timezone_changed = "timezone" in updates
            for field, value in updates.items():
                setattr(row, field, value)
            if row.status == ScheduleStatus.active and (cron_changed or timezone_changed):
                row.next_fire_at = self._next_after(
                    row.cron_expression,
                    row.timezone,
                    now,
                )

        row = await self._repository.mutate_locked(
            schedule_id,
            account_id,
            mutation,
        )
        return self._require_row(row, schedule_id)

    async def pause_schedule(self, schedule_id: str, account_id: str) -> ScheduleOut:
        def mutation(row: Schedule, _now: datetime) -> None:
            self._ensure_mutable(row)
            row.status = ScheduleStatus.paused

        row = await self._repository.mutate_locked(schedule_id, account_id, mutation)
        return self._require_row(row, schedule_id)

    async def resume_schedule(self, schedule_id: str, account_id: str) -> ScheduleOut:
        def mutation(row: Schedule, now: datetime) -> None:
            self._ensure_mutable(row)
            if row.status == ScheduleStatus.paused:
                row.next_fire_at = self._next_after(
                    row.cron_expression,
                    row.timezone,
                    now,
                )
                row.status = ScheduleStatus.active

        row = await self._repository.mutate_locked(schedule_id, account_id, mutation)
        return self._require_row(row, schedule_id)

    async def cancel_schedule(self, schedule_id: str, account_id: str) -> ScheduleOut:
        def mutation(row: Schedule, _now: datetime) -> None:
            row.status = ScheduleStatus.canceled
            row.next_fire_at = None

        row = await self._repository.mutate_locked(schedule_id, account_id, mutation)
        return self._require_row(row, schedule_id)

    async def delete_schedule(self, schedule_id: str, account_id: str) -> None:
        row = await self._repository.get(schedule_id, account_id)
        if row is None:
            raise ScheduleNotFoundError(f"Schedule '{schedule_id}' not found")
        if row.status != ScheduleStatus.canceled:
            raise ScheduleConflictError(
                "Schedule must be canceled before deletion."
            )
        await self._repository.delete_schedule(schedule_id, account_id)

    async def process_due_schedules(self, *, limit: int) -> DueBatchOut:
        result = await self._repository.claim_due(limit=limit, planner=self._plan_due)
        return DueBatchOut(
            schedules_claimed=result.schedules_claimed,
            occurrences_created=result.occurrences_created,
        )

    def _plan_due(self, schedule: Schedule, now: datetime) -> ScheduleAdvancePlan:
        due = schedule.next_fire_at
        if due is None or due > now:
            raise ScheduleConflictError(f"Schedule '{schedule.id}' was claimed before it was due")

        occurrences: list[datetime] = []
        if schedule.misfire_policy == ScheduleMisfirePolicy.fire_once:
            occurrences.append(due)
        elif schedule.misfire_policy == ScheduleMisfirePolicy.catch_up:
            cursor = due
            while cursor <= now and len(occurrences) < schedule.catch_up_limit:
                occurrences.append(cursor)
                cursor = self._next_after(
                    schedule.cron_expression,
                    schedule.timezone,
                    cursor,
                )

        return ScheduleAdvancePlan(
            occurrences=tuple(occurrences),
            next_fire_at=self._next_after(
                schedule.cron_expression,
                schedule.timezone,
                now,
            ),
            last_fire_at=(occurrences[-1] if occurrences else schedule.last_fire_at),
        )

    def _next_after(
        self,
        cron_expression: str,
        timezone_name: str,
        after: datetime,
    ) -> datetime:
        try:
            return self._calculator.next_after(cron_expression, timezone_name, after)
        except ScheduleCalculationError as exc:
            raise ScheduleValidationError(str(exc)) from exc

    @staticmethod
    def _ensure_mutable(schedule: Schedule) -> None:
        if schedule.status == ScheduleStatus.canceled:
            raise ScheduleConflictError(
                f"Schedule '{schedule.id}' is canceled and cannot be changed"
            )

    @staticmethod
    def _require_row(row: Schedule | None, schedule_id: str) -> ScheduleOut:
        if row is None:
            raise ScheduleNotFoundError(f"Schedule '{schedule_id}' not found")
        return ScheduleOut.model_validate(row)


# ─────────────────────────────────────────────────────────────
# Outbox publication
# ─────────────────────────────────────────────────────────────



class SchedulerOutboxPublisher:
    """Lease pending rows, publish idempotently, and record delivery.

    When a ``RunTriggerPort`` is wired (production), each due occurrence enqueues a
    ``trigger_run`` command on the execution layer. Without one (e.g. isolated tests),
    it falls back to the legacy ``WorkflowInvocationRequested`` publish.
    """

    def __init__(
        self,
        repository: SchedulerRepositoryPort,
        queue: QueuePort,
        *,
        run_trigger: RunTriggerPort | None = None,
        worker_id: str | None = None,
        lease_seconds: int = 30,
        retention_seconds: int = 86_400,
        prune_limit: int = 500,
    ) -> None:
        self._repository = repository
        self._queue = queue
        self._run_trigger = run_trigger
        self._worker_id = worker_id or f"schpub_{uuid.uuid4().hex[:16]}"
        self._lease_seconds = lease_seconds
        self._retention_seconds = retention_seconds
        self._prune_limit = prune_limit

    async def run_once(self, *, limit: int) -> OutboxPublishBatchOut:
        rows = await self._repository.claim_outbox(
            worker_id=self._worker_id,
            limit=limit,
            lease_seconds=self._lease_seconds,
        )
        published = 0
        failed = 0

        for row in rows:
            try:
                if self._run_trigger is not None:
                    # Preferred: enqueue a run on the execution layer (version-pinned at
                    # trigger time). The outbox idempotency key flows through for dedupe.
                    message_id = await self._run_trigger.trigger_run(
                        account_id=row.account_id,
                        workflow_id=row.workflow_id,
                        input_json=row.input_json,
                        trigger_source="schedule",
                        idempotency_key=row.idempotency_key,
                    )
                else:
                    # Legacy fallback: publish the shared invocation message.
                    trigger = WorkflowInvocationRequested.model_validate(
                        {
                            "event_id": row.event_id,
                            "idempotency_key": row.idempotency_key,
                            "account_id": row.account_id,
                            "schedule_id": row.schedule_id,
                            "workflow_installation_id": row.workflow_id,
                            "scheduled_time": row.occurrence_at,
                            "trigger_source_ref": (
                                f"schedule:{row.schedule_id}:{row.occurrence_at.isoformat()}"
                            ),
                            "input_json": row.input_json,
                        }
                    )
                    message_id = await self._queue.publish(
                        WORKFLOW_INVOCATIONS,
                        trigger.model_dump(mode="json", by_alias=True),
                        row.idempotency_key,
                    )
            except Exception as exc:
                failed += 1
                retry_delay = min(300, 2 ** min(row.attempt_count, 8))
                await self._repository.mark_outbox_failed(
                    row.id,
                    worker_id=self._worker_id,
                    error=f"{exc.__class__.__name__}: {exc}",
                    retry_delay_seconds=retry_delay,
                )
                log.exception(
                    "scheduler_outbox_publish_failed",
                    outbox_id=row.id,
                    account_id=row.account_id,
                    workflow_id=row.workflow_id,
                    schedule_id=row.schedule_id,
                    attempt=row.attempt_count,
                    worker_id=self._worker_id,
                    retry_delay_seconds=retry_delay,
                    error=str(exc),
                    exception_type=type(exc).__name__,
                )
                continue

            marked = await self._repository.mark_outbox_published(
                row.id,
                worker_id=self._worker_id,
                queue_message_id=message_id,
            )
            if marked:
                published += 1
                log.info(
                    "scheduler_trigger_published",
                    outbox_id=row.id,
                    schedule_id=row.schedule_id,
                    occurrence_at=row.occurrence_at.isoformat(),
                )

        if self._retention_seconds > 0:
            pruned = await self._repository.delete_published_outbox(
                retention_seconds=self._retention_seconds,
                limit=self._prune_limit,
            )
            if pruned:
                log.info("scheduler_outbox_pruned", count=pruned)

        return OutboxPublishBatchOut(
            claimed=len(rows),
            published=published,
            failed=failed,
        )


# ─────────────────────────────────────────────────────────────
# Background polling loops
# ─────────────────────────────────────────────────────────────



class SchedulerWorker:
    """Run bounded stateless polling loops; PostgreSQL provides coordination."""

    def __init__(
        self,
        service: SchedulerService,
        publisher: SchedulerOutboxPublisher,
        *,
        poll_interval_seconds: float,
        outbox_poll_interval_seconds: float,
        claim_batch_size: int,
        outbox_batch_size: int,
    ) -> None:
        self._service = service
        self._publisher = publisher
        self._poll_interval_seconds = poll_interval_seconds
        self._outbox_poll_interval_seconds = outbox_poll_interval_seconds
        self._claim_batch_size = claim_batch_size
        self._outbox_batch_size = outbox_batch_size
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        if self._tasks:
            return
        self._stop.clear()
        self._tasks = [
            asyncio.create_task(self._due_loop(), name="scheduler-due-poller"),
            asyncio.create_task(self._outbox_loop(), name="scheduler-outbox-publisher"),
        ]
        log.info("scheduler_worker_started", loops=len(self._tasks))

    async def stop(self) -> None:
        self._stop.set()
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []
        log.info("scheduler_worker_stopped")

    async def _due_loop(self) -> None:
        while not self._stop.is_set():
            try:
                result = await self._service.process_due_schedules(limit=self._claim_batch_size)
                if result.schedules_claimed:
                    log.info(
                        "scheduler_due_batch_committed",
                        schedules_claimed=result.schedules_claimed,
                        occurrences_created=result.occurrences_created,
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception(
                    "scheduler_due_poll_failed",
                    claim_batch_size=self._claim_batch_size,
                    poll_interval_seconds=self._poll_interval_seconds,
                )
            await self._wait(self._poll_interval_seconds)

    async def _outbox_loop(self) -> None:
        while not self._stop.is_set():
            try:
                result = await self._publisher.run_once(limit=self._outbox_batch_size)
                if result.claimed:
                    log.info(
                        "scheduler_outbox_batch_processed",
                        claimed=result.claimed,
                        published=result.published,
                        failed=result.failed,
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception(
                    "scheduler_outbox_poll_failed",
                    outbox_batch_size=self._outbox_batch_size,
                    poll_interval_seconds=self._outbox_poll_interval_seconds,
                )
            await self._wait(self._outbox_poll_interval_seconds)

    async def _wait(self, seconds: float) -> None:
        jittered_seconds = seconds * random.uniform(0.9, 1.1)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stop.wait(), timeout=jittered_seconds)
