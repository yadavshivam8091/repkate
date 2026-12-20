"""Workflow execution (Run) control-plane tests — stub-driven, no DB/sandbox.

In-memory fakes exercise the full trigger → execute → collect → complete loop
(and its failure / skip-if-running / no-live-version branches) with the real StubExecutor
+ real OutputCollector behind fake repositories.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from tests.fakes import FakeQueue, StubExecutor

from repkate_backend.modules.workflow_service.runs.adapters import OutputCollector
from repkate_backend.modules.workflow_service.runs.constants import (
    COMMAND_STREAM,
    IN_FLIGHT_STATUSES,
    SWEEPABLE_IN_FLIGHT_STATUSES,
    RunStatus,
)
from repkate_backend.modules.workflow_service.runs.models import (
    WorkflowRun,
    WorkflowRunResult,
)
from repkate_backend.modules.workflow_service.runs.ports import (
    DISPATCHED,
    ExecutionResult,
    LiveWorkflow,
    RunEventReceipt,
)
from repkate_backend.modules.workflow_service.runs.service import (
    WorkflowExecutionService,
)
from repkate_backend.modules.workflow_service.runs.workers import (
    RunRetentionWorker,
)


def test_parked_run_holds_scheduler_slot_but_is_spared_by_the_sweep() -> None:
    """waiting_approval must count as in-flight (scheduler skips → one run at a
    time, no concurrent portal access) yet be EXCLUDED from the dispatch-timeout
    sweep (a human gate may take hours; that is not a stuck run)."""
    assert RunStatus.waiting_approval in IN_FLIGHT_STATUSES
    assert RunStatus.waiting_approval not in SWEEPABLE_IN_FLIGHT_STATUSES
    assert SWEEPABLE_IN_FLIGHT_STATUSES < IN_FLIGHT_STATUSES


# --------------------------------------------------------------------------- #
# fakes
# --------------------------------------------------------------------------- #
class FakeRunRepo:
    def __init__(self) -> None:
        self.rows: dict[str, WorkflowRun] = {}

    async def create(self, run: WorkflowRun) -> WorkflowRun:
        if run.created_at is None:
            run.created_at = datetime.now(UTC)
        self.rows[run.id] = run
        return run

    async def get(self, run_id: str) -> WorkflowRun | None:
        return self.rows.get(run_id)

    async def get_for_account(self, run_id: str, account_id: str) -> WorkflowRun | None:
        row = self.rows.get(run_id)
        return row if row is not None and row.account_id == account_id else None

    async def update(self, run_id: str, **fields: Any) -> WorkflowRun | None:
        row = self.rows.get(run_id)
        if row is None:
            return None
        for key, value in fields.items():
            setattr(row, key, value)
        return row

    async def get_in_flight_for_workflow(self, workflow_id: str) -> WorkflowRun | None:
        for row in self.rows.values():
            if row.workflow_id == workflow_id and row.status in {
                RunStatus.queued.value,
                RunStatus.running.value,
                RunStatus.waiting_approval.value,
            }:
                return row
        return None

    async def mark_started(self, run_id: str) -> WorkflowRun | None:
        row = self.rows.get(run_id)
        if row is None or row.status != RunStatus.queued.value:
            return None
        # Claim-time TTL guard: a run past its deadline does not start (mirrors the
        # real repo's ``expires_at`` predicate) — the container skips it.
        if row.expires_at is not None and row.expires_at <= datetime.now(UTC):
            return None
        row.status = RunStatus.running.value
        row.started_at = datetime.now(UTC)
        return row

    async def list_queued_awaiting_dispatch(
        self, *, limit: int = 200
    ) -> list[WorkflowRun]:
        rows = [
            r
            for r in self.rows.values()
            if r.status == RunStatus.queued.value and r.started_at is None
        ]
        rows.sort(key=lambda r: r.created_at or datetime.min.replace(tzinfo=UTC))
        return rows[:limit]

    async def transition_status(
        self, run_id: str, *, expected: frozenset[str], new: str
    ) -> bool:
        row = self.rows.get(run_id)
        if row is None or row.status not in expected:
            return False
        row.status = new
        return True

    async def list_by_workflow(
        self,
        workflow_id: str,
        account_id: str,
        *,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> list[WorkflowRun]:
        rows = [
            r
            for r in self.rows.values()
            if r.workflow_id == workflow_id and r.account_id == account_id
            and (status is None or r.status == status)
        ]
        rows.sort(key=lambda r: r.created_at or datetime.min.replace(tzinfo=UTC), reverse=True)
        return rows[:limit]

    async def list_by_account(
        self,
        account_id: str,
        *,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> list[tuple[WorkflowRun, str | None]]:
        rows = [
            r
            for r in self.rows.values()
            if r.account_id == account_id and (status is None or r.status == status)
        ]
        rows.sort(key=lambda r: r.created_at or datetime.min.replace(tzinfo=UTC), reverse=True)
        return [(r, f"WF {r.workflow_id}") for r in rows[:limit]]


class FakeResultRepo:
    def __init__(self) -> None:
        self.rows: dict[str, WorkflowRunResult] = {}

    async def create(self, results: WorkflowRunResult) -> WorkflowRunResult:
        self.rows[results.run_id] = results
        return results

    async def get_for_run(self, run_id: str) -> WorkflowRunResult | None:
        return self.rows.get(run_id)

    async def update_for_run(self, run_id: str, **fields: Any) -> WorkflowRunResult | None:
        row = self.rows.get(run_id)
        if row is None:
            return None
        for key, value in fields.items():
            setattr(row, key, value)
        return row


class FakeStepRepo:
    """In-memory workflow_run_step scoreboard keyed by (run_id, step_id)."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict[str, Any]] = {}
        self.deleted_runs: list[str] = []

    async def upsert_status(self, **fields: Any) -> dict[str, Any]:
        key = (fields["run_id"], fields["step_id"])
        row = self.rows.setdefault(key, {})
        row.update({k: v for k, v in fields.items() if v is not None})
        row["status"] = fields["status"]
        return row

    async def delete_for_run(self, run_id: str) -> int:
        keys = [key for key in self.rows if key[0] == run_id]
        for key in keys:
            del self.rows[key]
        self.deleted_runs.append(run_id)
        return len(keys)

    async def list_for_run(self, run_id: str, account_id: str) -> list[dict[str, Any]]:
        return [row for (rid, _), row in self.rows.items() if rid == run_id]


class FakeWorkflowRead:
    def __init__(self, live: LiveWorkflow | None, draft: LiveWorkflow | None = None) -> None:
        self._live = live
        self._draft = draft

    async def get_live(self, workflow_id: str, account_id: str) -> LiveWorkflow | None:
        return self._live

    async def get_version(
        self, workflow_id: str, version_id: str, account_id: str
    ) -> LiveWorkflow | None:
        return self._live

    async def get_draft(self, workflow_id: str, account_id: str) -> LiveWorkflow | None:
        return self._draft


class FakeEvents:
    def __init__(self) -> None:
        self.frames: list[dict[str, Any]] = []

    async def publish_part(
        self,
        *,
        account_id: str,
        user_id: str,
        session_id: str | None,
        ref_id: str,
        part: dict[str, Any],
        persist: bool,
    ) -> None:
        self.frames.append(part)

    def types(self) -> list[str]:
        return [f["type"] for f in self.frames]


def _live() -> LiveWorkflow:
    return LiveWorkflow(
        workflow_version_id="wfv_live",
        workflow_json={"name": "W", "steps": [{"id": "s1"}]},
    )


def _service(
    *,
    live: LiveWorkflow | None = None,
    fail: bool = False,
) -> tuple[WorkflowExecutionService, FakeRunRepo, FakeResultRepo, FakeEvents]:
    runs = FakeRunRepo()
    results = FakeResultRepo()
    events = FakeEvents()
    service = WorkflowExecutionService(
        runs=runs,  # type: ignore[arg-type]
        results=results,  # type: ignore[arg-type]
        steps=FakeStepRepo(),  # type: ignore[arg-type]
        queue=FakeQueue(),
        executor=StubExecutor(fail=fail),
        output_collector=OutputCollector(results),  # type: ignore[arg-type]
        workflow_read=FakeWorkflowRead(live if live is not None else _live()),
    )
    return service, runs, results, events


def _trigger_msg(**over: Any) -> dict[str, Any]:
    msg: dict[str, Any] = {
        "command": "trigger_run",
        "accountId": "acct_1",
        "workflowId": "wf_1",
        "idempotencyKey": "idem_1",
        "userId": "usr_1",
        "sessionId": "conv_1",
        "payload": {"input_json": {"period": "2026-06"}, "trigger_source": "manual"},
    }
    msg.update(over)
    return msg


# --------------------------------------------------------------------------- #
# tests
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_trigger_run_happy_path() -> None:
    service, runs, results, events = _service()

    await service.handle_command(_trigger_msg())

    assert len(runs.rows) == 1
    run = next(iter(runs.rows.values()))
    assert run.status == RunStatus.completed.value
    assert run.workflow_version_id == "wfv_live"  # version-pinned
    assert run.ended_at is not None
    # outputs collected into results
    meta = results.rows[run.id]
    assert meta.outputs_json and meta.outputs_json[0]["kind"] == "report"


@pytest.mark.asyncio
async def test_second_trigger_creates_a_new_run_not_dropped() -> None:
    """Every trigger creates its own run and hands a ``start_run`` to the runtime —
    none is skipped or dropped. The RUNTIME (not the backend) serializes execution,
    so a pre-existing in-flight run is left untouched and a fresh run is created."""
    service, runs, _results, _events = _service()
    runs.rows["run_existing"] = WorkflowRun(
        id="run_existing",
        account_id="acct_1",
        workflow_id="wf_1",
        workflow_version_id="wfv_live",
        status=RunStatus.running.value,
        trigger_source="schedule",
        idempotency_key="idem_prev",
        ref_id="workflow_run:run_existing",
        created_at=datetime.now(UTC),
    )

    await service.handle_command(_trigger_msg(idempotencyKey="idem_2"))

    # A new run was created (not dropped); the pre-existing run is untouched.
    assert len(runs.rows) == 2
    assert runs.rows["run_existing"].status == RunStatus.running.value


@pytest.mark.asyncio
async def test_failed_execution_surfaces_error() -> None:
    service, runs, results, events = _service(fail=True)

    await service.handle_command(_trigger_msg())

    run = next(iter(runs.rows.values()))
    assert run.status == RunStatus.failed.value
    assert run.ended_at is not None
    assert results.rows[run.id].error_json is not None


class _RecordingDispatchExecutor:
    """Dispatch-mode executor stand-in: records the publish and returns DISPATCHED
    (does NOT complete the run — a container would, later)."""

    def __init__(self) -> None:
        self.published: list[str] = []

    async def execute(self, spec: Any, *, emit: Any) -> ExecutionResult:
        self.published.append(spec.run_id)
        return ExecutionResult(status=DISPATCHED)


def _dispatch_service(
    *, run_queue_ttl_sec: int = 0
) -> tuple[WorkflowExecutionService, FakeRunRepo, FakeResultRepo, _RecordingDispatchExecutor]:
    runs = FakeRunRepo()
    results = FakeResultRepo()
    executor = _RecordingDispatchExecutor()
    service = WorkflowExecutionService(
        runs=runs,  # type: ignore[arg-type]
        results=results,  # type: ignore[arg-type]
        steps=FakeStepRepo(),  # type: ignore[arg-type]
        queue=FakeQueue(),
        executor=executor,  # type: ignore[arg-type]
        output_collector=OutputCollector(results),  # type: ignore[arg-type]
        workflow_read=FakeWorkflowRead(_live()),
        execute_out_of_band=True,
        run_queue_ttl_sec=run_queue_ttl_sec,
    )
    return service, runs, results, executor


async def _drain_inflight(service: WorkflowExecutionService) -> None:
    import asyncio

    if service._inflight:
        await asyncio.gather(*list(service._inflight))


@pytest.mark.asyncio
async def test_dispatch_publishes_and_leaves_the_run_queued() -> None:
    """Dispatch never provisions: ``start_run`` goes onto the durable stream and the
    run stays ``queued`` until a container claims it and reports ``.../started``.
    The queue TTL — not any provision attempt — decides when to give up, so the
    client's input is never lost while no container is up."""
    service, runs, results, executor = _dispatch_service(run_queue_ttl_sec=3600)

    await service.handle_command(_trigger_msg())
    await _drain_inflight(service)

    run = next(iter(runs.rows.values()))
    assert run.status == RunStatus.queued.value  # NOT failed
    assert run.started_at is None
    assert run.expires_at is not None  # deadline stamped
    assert executor.published == [run.id]  # start_run still handed to the stream
    assert results.rows[run.id].error_json is None


@pytest.mark.asyncio
async def test_queued_run_past_ttl_is_skipped_at_claim_time() -> None:
    """When a container comes back and drains the backlog, a run whose deadline
    lapsed while queued is skipped (``mark_run_started`` returns False) and expired
    — the container moves on to the next message."""
    service, runs, results, _ = _dispatch_service()
    runs.rows["run_expired"] = WorkflowRun(
        id="run_expired",
        account_id="acct_1",
        workflow_id="wf_1",
        workflow_version_id="wfv_live",
        status=RunStatus.queued.value,
        trigger_source="manual",
        idempotency_key="idem_expired",
        ref_id="workflow_run:run_expired",
        started_at=None,
        expires_at=datetime.now(UTC) - timedelta(seconds=1),  # already lapsed
    )
    results.rows["run_expired"] = WorkflowRunResult(
        id="res_expired", run_id="run_expired", account_id="acct_1", input_json={}
    )

    claimed = await service.mark_run_started("run_expired")

    assert claimed is False  # container is told to skip it
    run = runs.rows["run_expired"]
    assert run.status == RunStatus.failed.value
    assert results.rows["run_expired"].error_json["code"] == "runtime_never_available"


@pytest.mark.asyncio
async def test_background_sweep_expires_unclaimed_queued_runs_past_ttl() -> None:
    """A run nothing ever claims is expired by the periodic sweep once past its
    deadline; a queued run still within its deadline is left waiting."""
    service, runs, results, _ = _dispatch_service()
    for rid, delta in (("run_old", -1), ("run_fresh", 3600)):
        runs.rows[rid] = WorkflowRun(
            id=rid,
            account_id="acct_1",
            workflow_id="wf_1",
            workflow_version_id="wfv_live",
            status=RunStatus.queued.value,
            trigger_source="manual",
            idempotency_key=f"idem_{rid}",
            ref_id=f"workflow_run:{rid}",
            started_at=None,
            expires_at=datetime.now(UTC) + timedelta(seconds=delta),
        )
        results.rows[rid] = WorkflowRunResult(
            id=f"res_{rid}", run_id=rid, account_id="acct_1", input_json={}
        )

    expired = await service.expire_stale_queued_runs()

    assert expired == 1
    assert runs.rows["run_old"].status == RunStatus.failed.value
    assert runs.rows["run_fresh"].status == RunStatus.queued.value  # still waiting


@pytest.mark.asyncio
async def test_no_live_version_skips_run() -> None:
    service, runs, _results, _events = _service(live=None)
    # FakeWorkflowRead(None) → not deployed.
    service._workflow_read = FakeWorkflowRead(None)  # type: ignore[attr-defined]

    await service.handle_command(_trigger_msg())

    assert len(runs.rows) == 0


@pytest.mark.asyncio
async def test_a_named_version_runs_without_a_live_one() -> None:
    """A draft on trial: the command names the version, so "not deployed" is no bar."""
    service, runs, _results, _events = _service(live=None)

    class DraftOnlyRead(FakeWorkflowRead):
        async def get_live(self, workflow_id: str, account_id: str) -> LiveWorkflow | None:
            return None

    service._workflow_read = DraftOnlyRead(_live())  # type: ignore[attr-defined]

    await service.handle_command(
        _trigger_msg(
            payload={
                "input_json": {},
                "trigger_source": "manual",
                "workflow_version_id": "wfv_draft",
            }
        )
    )

    run = next(iter(runs.rows.values()))
    assert run.workflow_version_id == _live().workflow_version_id


def _trial_msg() -> dict[str, Any]:
    return _trigger_msg(payload={"input_json": {}, "trigger_source": "manual", "trial": True})


@pytest.mark.asyncio
async def test_a_trial_runs_the_pending_draft_not_the_live_version() -> None:
    """"Try it once" on an unpublished part: the run pins to the draft's version
    row, so it executes and records exactly like a live run would."""
    service, runs, _results, _events = _service()
    draft = LiveWorkflow(workflow_version_id="wfv_draft", workflow_json={"steps": [{"id": "s1"}]})
    service._workflow_read = FakeWorkflowRead(None, draft=draft)  # type: ignore[attr-defined]

    await service.handle_command(_trial_msg())

    run = next(iter(runs.rows.values()))
    assert run.workflow_version_id == "wfv_draft"
    assert run.status == RunStatus.completed.value


@pytest.mark.asyncio
async def test_a_trial_with_nothing_pending_runs_the_live_version() -> None:
    service, runs, _results, _events = _service()
    service._workflow_read = FakeWorkflowRead(_live(), draft=None)  # type: ignore[attr-defined]

    await service.handle_command(_trial_msg())

    run = next(iter(runs.rows.values()))
    assert run.workflow_version_id == "wfv_live"


@pytest.mark.asyncio
async def test_unattended_run_emits_nothing() -> None:
    """A run with no session (scheduled, nobody watching) records but doesn't stream."""
    service, runs, _results, events = _service()

    await service.handle_command(_trigger_msg(sessionId=None))

    run = next(iter(runs.rows.values()))
    assert run.status == RunStatus.completed.value
    assert events.frames == []  # no session → no push


@pytest.mark.asyncio
async def test_trigger_run_publishes_command() -> None:
    """The producer seam (RunTriggerPort body) publishes a well-formed trigger_run."""
    service, _runs, _results, _events = _service()
    queue: FakeQueue = service._queue  # type: ignore[assignment]

    await service.trigger_run(
        account_id="acct_1",
        workflow_id="wf_1",
        input_json={"period": "2026-06"},
        trigger_source="schedule",
        idempotency_key="idem_sched_1",
    )

    assert len(queue.published) == 1
    stream, message = queue.published[0]
    assert stream == COMMAND_STREAM
    assert message["command"] == "trigger_run"
    assert message["workflowId"] == "wf_1"
    assert message["payload"]["trigger_source"] == "schedule"
    assert message["idempotencyKey"] == "idem_sched_1"


@pytest.mark.asyncio
async def test_read_list_and_detail() -> None:
    service, _runs, _results, _events = _service()
    await service.handle_command(_trigger_msg())

    listed = await service.list_runs(
        workflow_id="wf_1", account_id="acct_1", status=None, limit=50, cursor=None
    )
    assert len(listed) == 1
    detail = await service.get_run_detail(run_id=listed[0].id, account_id="acct_1")
    assert detail is not None
    run, meta = detail
    assert run.status == RunStatus.completed.value
    assert meta is not None and meta.outputs_json


@pytest.mark.asyncio
async def test_account_runs_feed_pairs_workflow_name() -> None:
    service, _runs, _results, _events = _service()
    await service.handle_command(_trigger_msg())

    feed = await service.list_account_runs(
        account_id="acct_1", status=None, limit=50, cursor=None
    )
    assert len(feed) == 1
    run, workflow_name = feed[0]
    assert run.status == RunStatus.completed.value
    assert workflow_name == "WF wf_1"  # joined name surfaced for the feed


# --------------------------------------------------------------------------- #
# domain-event plane (workflow_event_service producer wiring)
# --------------------------------------------------------------------------- #
class FakeDomainPublisher:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def publish_run_event(self, **kwargs: Any) -> RunEventReceipt:
        self.events.append(kwargs)
        return RunEventReceipt(
            event_id=f"evt_{len(self.events)}", sequence=len(self.events)
        )

    async def purge_run_events(self, run_id: str) -> int:
        before = len(self.events)
        self.events = [e for e in self.events if e["run_id"] != run_id]
        return before - len(self.events)

    async def purge_superseded_activity(self) -> int:
        return 0


def _service_with_events(
    *, fail: bool = False
) -> tuple[WorkflowExecutionService, FakeRunRepo, FakeStepRepo, FakeDomainPublisher, FakeEvents]:
    runs = FakeRunRepo()
    results = FakeResultRepo()
    steps = FakeStepRepo()
    publisher = FakeDomainPublisher()
    events = FakeEvents()
    service = WorkflowExecutionService(
        runs=runs,  # type: ignore[arg-type]
        results=results,  # type: ignore[arg-type]
        steps=steps,  # type: ignore[arg-type]
        queue=FakeQueue(),
        executor=StubExecutor(fail=fail),
        output_collector=OutputCollector(results),  # type: ignore[arg-type]
        workflow_read=FakeWorkflowRead(_live()),
        domain_events=publisher,
    )
    return service, runs, steps, publisher, events


@pytest.mark.asyncio
async def test_run_lifecycle_publishes_domain_events() -> None:
    """RUN_STARTED/STEP_*/RUN_FINISHED frames become durable domain events."""
    service, runs, _steps, publisher, _events = _service_with_events()

    await service.handle_command(_trigger_msg())

    types = [event["event_type"] for event in publisher.events]
    assert types[0] == "run.started"
    assert types[-1] == "run.completed"
    run = next(iter(runs.rows.values()))
    assert all(event["run_id"] == run.id for event in publisher.events)
    assert all(event["account_id"] == "acct_1" for event in publisher.events)


@pytest.mark.asyncio
async def test_unattended_run_still_publishes_domain_events() -> None:
    """No chat session → no conversation push, but domain events still flow."""
    service, _runs, _steps, publisher, events = _service_with_events()

    await service.handle_command(_trigger_msg(sessionId=None))

    assert events.frames == []  # chat plane silent
    assert publisher.events[0]["event_type"] == "run.started"
    assert publisher.events[-1]["event_type"] == "run.completed"


@pytest.mark.asyncio
async def test_step_scoreboard_projected_synchronously() -> None:
    """STEP frames update workflow_run_step + the run's resume cursor in the
    producer path (state truth never rides the live-delivery plane)."""
    service, runs, steps, publisher, _events = _service_with_events()

    await service.handle_command(_trigger_msg())

    run = next(iter(runs.rows.values()))
    # Stub emits step_started + step_finished for its single "execute" step.
    row = steps.rows[(run.id, "execute")]
    assert row["status"] == "completed"
    assert row["last_event_id"]  # stamped from the publish receipt
    # Resume cursor advanced to the last published sequence.
    assert run.latest_event_sequence == len(publisher.events)


@pytest.mark.asyncio
async def test_failed_step_marks_scoreboard_failed() -> None:
    service, runs, steps, _publisher, _events = _service_with_events(fail=True)

    await service.handle_command(_trigger_msg())

    run = next(iter(runs.rows.values()))
    # The step reads failed, not running: the executor closes the span on the way
    # out, so a failed run never leaves a step that looks like it is still going.
    assert steps.rows[(run.id, "execute")]["status"] == "failed"
    assert run.status == RunStatus.failed.value


@pytest.mark.asyncio
async def test_list_run_steps_scoreboard_read() -> None:
    """Owned run → its scoreboard rows; foreign run → None (404)."""
    service, runs, steps, _publisher, _events = _service_with_events()
    await service.handle_command(_trigger_msg())
    run = next(iter(runs.rows.values()))

    listed = await service.list_run_steps(run_id=run.id, account_id="acct_1")
    assert listed is not None and len(listed) == len(
        [k for k in steps.rows if k[0] == run.id]
    )
    assert await service.list_run_steps(run_id=run.id, account_id="acct_other") is None


def test_run_detail_carries_links_and_resume_cursor() -> None:
    """The FE discovers stream/events/steps URLs from the payload, never hardcodes."""
    from datetime import UTC, datetime

    from repkate_backend.modules.workflow_service.runs.schemas import (
        WorkflowRunDetailOut,
    )

    run = WorkflowRun(
        id="run_x",
        account_id="acct_1",
        workflow_id="wf_1",
        workflow_version_id="wfv_1",
        status=RunStatus.completed.value,
        trigger_source="manual",
        idempotency_key="idem_x",
        ref_id="workflow_run:run_x",
        created_at=datetime.now(UTC),
    )
    run.latest_event_sequence = 7
    out = WorkflowRunDetailOut.from_run(run, None)
    base = "/api/v1/workflow-orchestration/runs/run_x"
    assert out.links.stream == f"{base}/stream"
    assert out.links.events == f"{base}/events"
    assert out.links.steps == f"{base}/steps"
    assert out.latest_event_sequence == 7


def test_frame_map_matches_event_service_enum() -> None:
    """The module-owned string map must stay in lockstep with RunEventType."""
    from repkate_backend.modules.workflow_service.events.constants import RunEventType
    from repkate_backend.modules.workflow_service.runs.service import (
        _FRAME_TO_DOMAIN_EVENT,
    )

    assert set(_FRAME_TO_DOMAIN_EVENT.values()) == {t.value for t in RunEventType}


# --------------------------------------------------------------------------- #
# retention (runs are the retention unit)
# --------------------------------------------------------------------------- #
class FakeRetentionRuns:
    """Run repo surface the retention worker uses: ranked prunables + delete."""

    def __init__(self, prunable_by_keep: dict[int, list[str]]) -> None:
        self._prunable_by_keep = prunable_by_keep
        self.deleted: list[str] = []

    async def list_prunable_run_ids(
        self, *, keep_per_workflow: int, limit: int = 200
    ) -> list[str]:
        return list(self._prunable_by_keep.get(keep_per_workflow, []))[:limit]

    async def delete_runs(self, run_ids: list[str]) -> int:
        self.deleted.extend(run_ids)
        return len(run_ids)


@pytest.mark.asyncio
async def test_retention_trims_runs_then_logs() -> None:
    """Past-window runs are deleted whole; older-but-kept runs lose logs only."""
    # keep=50 → run_old is past the window; keep=20 → run_mid keeps run+result
    # but loses its logs (steps + activity events).
    runs = FakeRetentionRuns({50: ["run_old"], 20: ["run_mid"]})
    steps = FakeStepRepo()
    steps.rows[("run_old", "s1")] = {"status": "completed"}
    steps.rows[("run_mid", "s1")] = {"status": "completed"}
    publisher = FakeDomainPublisher()
    publisher.events = [
        {"run_id": "run_old", "event_type": "run.completed"},
        {"run_id": "run_mid", "event_type": "run.completed"},
    ]
    worker = RunRetentionWorker(
        FakeQueue(),
        runs=runs,  # type: ignore[arg-type]
        steps=steps,  # type: ignore[arg-type]
        domain_events=publisher,
    )

    counts = await worker.run_once()

    assert runs.deleted == ["run_old"]  # whole-run delete past keep window
    assert steps.deleted_runs == ["run_old", "run_mid"]  # both lose scoreboards
    assert all(e["run_id"] not in {"run_old", "run_mid"} for e in publisher.events)
    assert counts["runs_deleted"] == 1
    assert counts["logs_trimmed"] >= 1
