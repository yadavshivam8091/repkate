"""Scheduler domain: constants, exceptions, ORM models, API/worker contracts, ports. Everything with no behavior of its own, in one place. Previously five files"""


from __future__ import annotations

import builtins
import enum
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.core.exceptions import (
    AppError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from repkate_backend.db.base import Base, IdMixin, TimestampMixin

# ─────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────

API_PREFIX: Final[str] = "/api/v1/scheduler"
API_TAG: Final[str] = "scheduler"


# ─────────────────────────────────────────────────────────────
# Exceptions
# ─────────────────────────────────────────────────────────────

class ScheduleNotFoundError(NotFoundError):
    code = "schedule_not_found"


class SchedulerBackendError(AppError):
    status_code = 502
    code = "scheduler_backend_error"


class ScheduleValidationError(ValidationError):
    code = "schedule_validation_error"


class ScheduleConflictError(ConflictError):
    code = "schedule_conflict"


# ─────────────────────────────────────────────────────────────
# ORM models
# ─────────────────────────────────────────────────────────────

def _enum_values(enum_cls: type[enum.StrEnum]) -> list[str]:
    return [member.value for member in enum_cls]


class ScheduleStatus(enum.StrEnum):
    """Lifecycle state for a durable schedule."""

    active = "active"
    paused = "paused"
    canceled = "canceled"


class ScheduleMisfirePolicy(enum.StrEnum):
    """How a worker handles occurrences missed before a due claim."""

    skip = "skip"
    fire_once = "fire_once"
    catch_up = "catch_up"


class Schedule(Base, IdMixin, TimestampMixin):
    """A recurring workflow trigger owned by Scheduler Service."""

    __tablename__ = "schedule"
    __table_args__ = (
        CheckConstraint(
            "catch_up_limit >= 1 AND catch_up_limit <= 100",
            name="schedule_catch_up_limit",
        ),
        Index(
            "ix_schedule_due_active",
            "next_fire_at",
            "id",
            postgresql_where=text("status = 'active'"),
        ),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workflow_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("workflow.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cron_expression: Mapped[str] = mapped_column(String(200), nullable=False)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False, default="UTC")
    next_fire_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_fire_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    misfire_policy: Mapped[ScheduleMisfirePolicy] = mapped_column(
        SAEnum(
            ScheduleMisfirePolicy,
            name="schedule_misfire_policy_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=ScheduleMisfirePolicy.fire_once,
        server_default=ScheduleMisfirePolicy.fire_once.value,
    )
    catch_up_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    status: Mapped[ScheduleStatus] = mapped_column(
        SAEnum(
            ScheduleStatus,
            name="schedule_status_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=ScheduleStatus.active,
        server_default=ScheduleStatus.active.value,
    )
    input_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class SchedulerOutbox(Base, IdMixin, TimestampMixin):
    """A durable schedule occurrence waiting for QueuePort publication."""

    __tablename__ = "scheduler_outbox"
    __table_args__ = (
        Index(
            "ix_scheduler_outbox_pending",
            "available_at",
            "id",
            postgresql_where=text("published_at IS NULL"),
        ),
        # Bounded pruning of delivered rows (housekeeping) — keeps the table small.
        Index(
            "ix_scheduler_outbox_published",
            "published_at",
            postgresql_where=text("published_at IS NOT NULL"),
        ),
    )

    schedule_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("schedule.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    event_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False, unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False, unique=True)
    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workflow_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("workflow.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    occurrence_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    input_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_by: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    queue_message_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)


# ─────────────────────────────────────────────────────────────
# API / worker contracts
# ─────────────────────────────────────────────────────────────

class ScheduleCreate(BaseModel):
    """Create an active recurring workflow schedule."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: str = Field(..., min_length=1, max_length=80)
    cron_expression: str = Field(..., min_length=1, max_length=200)
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    misfire_policy: ScheduleMisfirePolicy = ScheduleMisfirePolicy.fire_once
    catch_up_limit: int = Field(default=1, ge=1, le=100)
    input_json: dict[str, Any] | None = None


class ScheduleUpdate(BaseModel):
    """Patch mutable schedule configuration."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: str | None = Field(default=None, min_length=1, max_length=80)
    cron_expression: str | None = Field(default=None, min_length=1, max_length=200)
    timezone: str | None = Field(default=None, min_length=1, max_length=100)
    misfire_policy: ScheduleMisfirePolicy | None = None
    catch_up_limit: int | None = Field(default=None, ge=1, le=100)
    input_json: dict[str, Any] | None = None

    @model_validator(mode="after")
    def reject_null_for_required_columns(self) -> ScheduleUpdate:
        nullable_only_for_omission = {
            "workflow_id",
            "cron_expression",
            "timezone",
            "misfire_policy",
            "catch_up_limit",
        }
        explicit_nulls = {
            field
            for field in nullable_only_for_omission
            if field in self.model_fields_set and getattr(self, field) is None
        }
        if explicit_nulls:
            names = ", ".join(sorted(explicit_nulls))
            raise ValueError(f"Fields cannot be null: {names}")
        return self


class ScheduleOut(BaseModel):
    """Account-scoped durable schedule representation."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    workflow_id: str
    cron_expression: str
    timezone: str
    next_fire_at: datetime | None
    last_fire_at: datetime | None
    misfire_policy: ScheduleMisfirePolicy
    catch_up_limit: int
    status: ScheduleStatus
    input_json: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class SchedulerStatusOut(BaseModel):
    """Bounded scheduler health snapshot; never embeds all schedules."""

    backend: str
    active_count: int
    paused_count: int
    canceled_count: int
    pending_outbox_count: int


class DueBatchOut(BaseModel):
    """Result of one due-schedule claim transaction."""

    schedules_claimed: int
    occurrences_created: int


class OutboxPublishBatchOut(BaseModel):
    """Result of one outbox publish batch."""

    claimed: int
    published: int
    failed: int


# ─────────────────────────────────────────────────────────────
# Ports
# ─────────────────────────────────────────────────────────────

@dataclass(frozen=True, slots=True)
class ScheduleAdvancePlan:
    """Atomic cursor and outbox changes for one locked due schedule."""

    occurrences: tuple[datetime, ...]
    next_fire_at: datetime
    last_fire_at: datetime | None


@dataclass(frozen=True, slots=True)
class DueClaimResult:
    """Counts committed by one due-schedule transaction."""

    schedules_claimed: int
    occurrences_created: int


@dataclass(frozen=True, slots=True)
class SchedulerStats:
    """Bounded status counters."""

    active_count: int
    paused_count: int
    canceled_count: int
    pending_outbox_count: int


ScheduleMutation = Callable[[Schedule, datetime], None]
DuePlanner = Callable[[Schedule, datetime], ScheduleAdvancePlan]


class SchedulerRepositoryPort(Protocol):
    """Durable schedule and outbox persistence boundary."""

    async def database_now(self) -> datetime:
        """Return authoritative database time."""

    async def create(self, **kwargs: object) -> Schedule:
        """Insert a schedule."""

    async def get(self, schedule_id: str, account_id: str) -> Schedule | None:
        """Get one account-scoped schedule."""

    async def list_schedules(
        self,
        account_id: str,
        *,
        status: ScheduleStatus | None,
        limit: int,
        offset: int,
    ) -> list[Schedule]:
        """List account-scoped schedules."""

    async def mutate_locked(
        self,
        schedule_id: str,
        account_id: str,
        mutation: ScheduleMutation,
    ) -> Schedule | None:
        """Lock, mutate, and commit one schedule."""

    async def claim_due(self, *, limit: int, planner: DuePlanner) -> DueClaimResult:
        """Lock due rows, advance them, and create outbox rows atomically."""

    async def stats(self) -> SchedulerStats:
        """Return bounded schedule and outbox counters."""

    async def claim_outbox(
        self,
        *,
        worker_id: str,
        limit: int,
        lease_seconds: int,
    ) -> builtins.list[SchedulerOutbox]:
        """Lease unpublished outbox rows."""

    async def mark_outbox_published(
        self,
        outbox_id: str,
        *,
        worker_id: str,
        queue_message_id: str,
    ) -> bool:
        """Mark a leased outbox row delivered."""

    async def mark_outbox_failed(
        self,
        outbox_id: str,
        *,
        worker_id: str,
        error: str,
        retry_delay_seconds: int,
    ) -> bool:
        """Release a leased outbox row for retry."""

    async def delete_schedule(self, schedule_id: str, account_id: str) -> bool:
        """Hard-delete a canceled schedule row. Returns True if a row was deleted."""

    async def delete_published_outbox(self, *, retention_seconds: int, limit: int) -> int:
        """Prune delivered outbox rows older than the retention window (bounded)."""


class WorkflowReadPort(Protocol):
    """Account-scoped workflow existence validation (target of a schedule).

    Backed by the live ``workflow_api_service`` workflow repo; raises
    ``WorkflowNotFoundError`` when the workflow doesn't exist for the account.
    """

    async def get_workflow(self, workflow_id: str, account_id: str) -> object:
        """Return the workflow or raise ``WorkflowNotFoundError``."""


class RunTriggerPort(Protocol):
    """Outbound: enqueue a run when a schedule fires.

    Satisfied by ``workflow_execution_service`` (which publishes a ``trigger_run``
    command). The single producer seam shared with manual / proactive / connector
    triggers — the scheduler stays ignorant of run internals. ``idempotency_key``
    (the outbox occurrence key) flows through for end-to-end dedupe.
    """

    async def trigger_run(
        self,
        *,
        account_id: str,
        workflow_id: str,
        input_json: dict[str, Any] | None,
        trigger_source: str,
        idempotency_key: str,
    ) -> str:
        """Enqueue the run; return the idempotency key."""
