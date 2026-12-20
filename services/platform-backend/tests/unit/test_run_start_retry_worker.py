"""The gap Temporal-as-the-queue leaves: a run written to the DB while Temporal
was unreachable. Without this sweeper it sits queued until its TTL expires."""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.runs.workers.run_start_retry_worker import (
    RunStartRetryWorker,
)


class _Run:
    def __init__(self, run_id: str) -> None:
        self.id = run_id


class _Runs:
    def __init__(self, pending: list[_Run], orphaned: list[_Run] | None = None) -> None:
        self.pending = pending
        self.orphaned = orphaned or []
        self.limits: list[int] = []
        self.orphan_cutoffs: list[Any] = []

    async def list_queued_awaiting_dispatch(self, *, limit: int = 200) -> list[_Run]:
        self.limits.append(limit)
        return self.pending

    async def list_stale_in_flight(self, *, inactive_before: Any, limit: int = 100) -> list[_Run]:
        self.orphan_cutoffs.append(inactive_before)
        return self.orphaned


class _Service:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.started: list[str] = []

    async def retry_start(self, run: _Run) -> None:
        if self.fail:
            raise ConnectionError("temporal unreachable")
        self.started.append(run.id)


def _worker(runs: _Runs, service: _Service) -> RunStartRetryWorker:
    return RunStartRetryWorker(
        queue=None,  # type: ignore[arg-type] — the loop never consumes a queue
        runs=runs,  # type: ignore[arg-type]
        service=service,  # type: ignore[arg-type]
    )


@pytest.mark.asyncio
async def test_queued_runs_are_re_offered_once_temporal_is_back() -> None:
    runs = _Runs([_Run("run_1"), _Run("run_2")])
    service = _Service()

    retried = await _worker(runs, service).run_once()

    assert retried == 2
    assert service.started == ["run_1", "run_2"]


@pytest.mark.asyncio
async def test_a_still_down_temporal_leaves_the_runs_queued() -> None:
    """The run must survive the failed retry so the NEXT tick can try again —
    a retry that consumed the backlog on failure would lose the run."""
    runs = _Runs([_Run("run_1")])
    service = _Service(fail=True)

    retried = await _worker(runs, service).run_once()

    assert retried == 0
    assert service.started == []


@pytest.mark.asyncio
async def test_one_bad_run_does_not_block_the_rest_of_the_batch() -> None:
    runs = _Runs([_Run("bad"), _Run("good")])

    class _Selective(_Service):
        async def retry_start(self, run: _Run) -> None:
            if run.id == "bad":
                raise ValueError("this run is unstartable")
            self.started.append(run.id)

    service = _Selective()
    retried = await _worker(runs, service).run_once()

    assert retried == 1
    assert service.started == ["good"]


@pytest.mark.asyncio
async def test_the_pass_is_bounded() -> None:
    """An outage can leave thousands queued; one tick must not try them all."""
    runs = _Runs([])
    await _worker(runs, _Service()).run_once()

    assert runs.limits == [50]


@pytest.mark.asyncio
async def test_nothing_queued_is_a_no_op() -> None:
    service = _Service()
    assert await _worker(_Runs([]), service).run_once() == 0
    assert service.started == []


@pytest.mark.asyncio
async def test_orphaned_runs_are_re_attached_after_a_restart() -> None:
    """A backend restart drops the await while the workflow keeps running in
    Temporal. Re-offering the run attaches to it — the executor is
    start-or-attach, so this cannot start a second one."""
    runs = _Runs([], orphaned=[_Run("run_orphan")])
    service = _Service()

    retried = await _worker(runs, service).run_once()

    assert retried == 1
    assert service.started == ["run_orphan"]


@pytest.mark.asyncio
async def test_only_runs_quiet_for_a_while_count_as_orphaned() -> None:
    """A slow provider call is not an orphan, so the cutoff must be in the past."""
    from datetime import UTC, datetime

    runs = _Runs([])
    await _worker(runs, _Service()).run_once()

    assert runs.orphan_cutoffs[0] < datetime.now(UTC)
