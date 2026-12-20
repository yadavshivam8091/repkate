"""Durable user interaction lifecycle."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import get_logger

from .user_interaction_models import UserInteraction, UserInteractionStatus, UserInteractionType
from .user_interaction_repository import UserInteractionRepository
from .user_interaction_schemas import (
    RuntimeInteractionCreate,
    RuntimeInteractionOut,
    RuntimeInteractionUpdate,
    UserInteractionComplete,
    UserInteractionCreate,
    UserInteractionOut,
)

log = get_logger(__name__)


class GateAnswerPublisherPort(Protocol):
    """Notify a dispatch-mode run's runtime container that its gate was answered.

    Completing the interaction row alone does nothing — the container is
    parked in ``DBOS.recv_async(topic=gate_id)`` inside a real process and has
    no way to observe a database row changing. This port is the missing
    signal: it must publish a ``gate_answer`` command onto the SAME workflow
    command stream ``trigger_run`` uses, which the runtime's own
    ``GateAnswerHandler`` picks up and delivers via ``DBOS.send_async`` —
    unblocking the wait immediately instead of leaving it to the ~60s Redis
    consumer-group redelivery loop to eventually replay past it (harmless per
    DBOS's replay-safety, but the run would otherwise sit parked forever if
    nothing else ever nudges it, and always wastefully looping until it does).
    """

    async def publish_gate_answer(
        self, *, run_id: str, gate_id: str, value: dict[str, Any], interaction_id: str
    ) -> None: ...


class RunGateLifecyclePort(Protocol):
    """Reflect a run's HITL wait-state on its run row. Parking at a gate must show
    the run as waiting (not running) and, crucially, exempt it from the
    dispatch-timeout sweep — a human may take hours. Resuming flips it back to
    running so the sweep protects the post-gate execution again. Both are
    conditional transitions, so a run the result consumer already finalized is
    never disturbed."""

    async def mark_waiting_for_gate(self, run_id: str) -> None: ...

    async def mark_resumed_from_gate(self, run_id: str) -> None: ...


class UserInteractionService(BaseService):
    def __init__(
        self,
        repository: UserInteractionRepository,
        *,
        gate_answers: GateAnswerPublisherPort | None = None,
        run_lifecycle: RunGateLifecyclePort | None = None,
    ) -> None:
        self._repository = repository
        self._gate_answers = gate_answers
        self._run_lifecycle = run_lifecycle

    def set_gate_answer_publisher(self, publisher: GateAnswerPublisherPort) -> None:
        """Late-bind the publisher — the module builds it in ``register(app)``,
        after this service is already constructed in ``__init__``."""
        self._gate_answers = publisher

    def set_run_gate_lifecycle(self, lifecycle: RunGateLifecyclePort) -> None:
        """Late-bind the run-status hook (see ``set_gate_answer_publisher``)."""
        self._run_lifecycle = lifecycle

    async def create_pending_action(
        self,
        account_id: str,
        user_id: str | None,
        req: UserInteractionCreate,
    ) -> UserInteractionOut:
        row = await self._repository.create(
            UserInteraction(
                id=new_id("pending_action"),
                account_id=account_id,
                user_id=user_id,
                interaction_type=req.interaction_type,
                source_ref=req.source_ref,
                status=UserInteractionStatus.pending,
                prompt_json=req.prompt_json,
                side_effecting=req.side_effecting,
                parent_run_class=req.parent_run_class,
                expires_at=req.expires_at,
            )
        )
        return UserInteractionOut.model_validate(row)

    async def get_action(self, interaction_id: str, account_id: str) -> UserInteractionOut:
        row = await self._repository.get(interaction_id, account_id)
        if row is None:
            raise ValueError(f"User interaction not found: {interaction_id}")
        return UserInteractionOut.model_validate(row)

    async def list_pending(self, account_id: str) -> list[UserInteractionOut]:
        rows = await self._repository.list_pending(account_id)
        return [UserInteractionOut.model_validate(row) for row in rows]

    async def complete_action(
        self,
        interaction_id: str,
        account_id: str,
        req: UserInteractionComplete,
    ) -> UserInteractionOut:
        row = await self._repository.get(interaction_id, account_id)
        if row is None:
            raise ValueError(f"User interaction not found: {interaction_id}")
        if row.status == UserInteractionStatus.completed:
            return UserInteractionOut.model_validate(row)
        if row.status != UserInteractionStatus.pending:
            raise ValueError(f"User interaction is not pending: {interaction_id}")
        updated = await self._repository.complete(
            row,
            response_json=req.response_json,
            completed_at=datetime.now(UTC),
        )
        # A runtime-originated gate (run_id + op_id set) has a container parked
        # on this exact answer — wake it, and flip the run back to running so the
        # dispatch-timeout sweep protects its post-gate execution again. Anything
        # else (a platform-level pending_action with no run behind it) has nothing
        # to notify.
        if row.run_id and row.op_id:
            await self._resume_run_for_gate(interaction_id, row.run_id)
            if self._gate_answers is not None:
                try:
                    await self._gate_answers.publish_gate_answer(
                        run_id=row.run_id,
                        gate_id=row.op_id,
                        value=req.response_json,
                        interaction_id=interaction_id,
                    )
                except Exception as exc:  # noqa: BLE001 - the interaction is already
                    # completed; a notify failure must not undo that. The run falls
                    # back to the redelivery loop (wasteful, not wrong) until the
                    # dispatch-timeout sweep reclaims it.
                    log.warning(
                        "gate_answer_publish_failed",
                        interaction_id=interaction_id,
                        run_id=row.run_id,
                        error=str(exc),
                    )
        return UserInteractionOut.model_validate(updated)

    async def _resume_run_for_gate(self, interaction_id: str, run_id: str) -> None:
        """Best-effort run-status flip on answer (waiting_approval → running).
        A failure here must not undo the completed interaction."""
        if self._run_lifecycle is None:
            return
        try:
            await self._run_lifecycle.mark_resumed_from_gate(run_id)
        except Exception as exc:  # noqa: BLE001 - status hint only, never fatal
            log.warning(
                "run_resume_status_failed",
                interaction_id=interaction_id,
                run_id=run_id,
                error=str(exc),
            )

    async def complete_for_source(
        self,
        account_id: str,
        source_ref: str,
        *,
        response_json: dict[str, object] | None = None,
    ) -> int:
        """Complete all pending interactions for a ``source_ref`` (HITL resume).

        Idempotent — returns how many were transitioned. Used by the orchestrator
        when a gate is answered (``continue``) so the durable interaction rows don't
        linger ``pending`` after the run resumes.
        """
        return await self._repository.complete_pending_for_source(
            account_id,
            source_ref,
            response_json=response_json or {},
            completed_at=datetime.now(UTC),
        )

    async def create_runtime_interaction(
        self, account_id: str, run_id: str, req: RuntimeInteractionCreate
    ) -> RuntimeInteractionOut:
        if req.run_id != run_id:
            raise ValueError("run_id does not match URL")
        existing = await self._repository.get_by_interaction_key(req.interaction_key)
        if existing is not None:
            if existing.account_id != account_id or existing.run_id != run_id:
                raise ValueError("interaction_key is already owned by another run")
            return self._runtime_out(existing)
        try:
            interaction_type = UserInteractionType(req.kind)
        except ValueError:
            interaction_type = UserInteractionType.runtime_user_input
        row = await self._repository.create(
            UserInteraction(
                id=new_id("pending_action"),
                account_id=account_id,
                user_id=None,
                interaction_type=interaction_type,
                source_ref=req.interaction_key,
                interaction_key=req.interaction_key,
                run_id=run_id,
                op_id=req.op_id,
                protocol=req.protocol,
                status=UserInteractionStatus.pending,
                prompt_json={"prompt": req.prompt} if req.prompt is not None else {},
                context_json=req.context_json,
                agui_interrupt_json=req.agui_interrupt,
                required_refs_json=req.required_refs,
                output_bindings_json=req.output_bindings,
                expires_at=req.expires_at,
            )
        )
        # The run just parked on this gate: flip it to waiting_approval so the
        # dispatch-timeout sweep spares it and the UI shows it waiting. Best-effort
        # and conditional — never fatal to interaction creation.
        if self._run_lifecycle is not None:
            try:
                await self._run_lifecycle.mark_waiting_for_gate(run_id)
            except Exception as exc:  # noqa: BLE001 - status hint only, never fatal
                log.warning(
                    "run_waiting_status_failed", run_id=run_id, error=str(exc)
                )
        return self._runtime_out(row)

    async def update_runtime_interaction(
        self, account_id: str, run_id: str, interaction_key: str, req: RuntimeInteractionUpdate
    ) -> RuntimeInteractionOut:
        if req.run_id != run_id or req.interaction_key != interaction_key:
            raise ValueError("interaction identity does not match URL")
        row = await self._repository.get_by_interaction_key(interaction_key)
        if row is None or row.account_id != account_id or row.run_id != run_id:
            raise ValueError(f"User interaction not found: {interaction_key}")
        if row.op_id != req.op_id:
            raise ValueError("op_id does not match interaction")
        if row.status.value == req.status:
            return self._runtime_out(row)
        try:
            status = UserInteractionStatus(req.status)
        except ValueError as exc:
            raise ValueError(f"Unsupported interaction status: {req.status}") from exc
        updated = await self._repository.update_runtime(
            row,
            status=status,
            response_json={"value": req.value_json},
            completed_at=req.submitted_at
            if status == UserInteractionStatus.submitted
            else row.completed_at,
        )
        return self._runtime_out(updated)

    async def list_for_run(self, account_id: str, run_id: str) -> list[UserInteractionOut]:
        return [
            UserInteractionOut.model_validate(row)
            for row in await self._repository.list_for_run(run_id, account_id)
        ]

    @staticmethod
    def _runtime_out(row: UserInteraction) -> RuntimeInteractionOut:
        assert row.interaction_key is not None
        return RuntimeInteractionOut(
            interaction_key=row.interaction_key, interaction_id=row.id, status=row.status.value
        )
