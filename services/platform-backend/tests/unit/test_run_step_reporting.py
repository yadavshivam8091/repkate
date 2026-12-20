"""The engine's step report, as this side sees it.

The engine publishes straight to the queue and this backend is one consumer, so
neither the backend nor the database being down can fail a run — the reports
wait in the stream and drain when the consumer returns.

The wire format is pinned on the producer side too (RedisStepReportQueueTest in
the engine); a mismatch is silent, because the consumer simply never matches.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.runs.workers.run_step_writer_worker import (
    MAX_OUTPUT_CHARS,
    RunStepWriterWorker,
)
from repkate_backend.shared.messaging.streams import GROUP_RUN_STEP_WRITER, RUN_STEPS


class _Queue:
    async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
        return "msg-1"


class _Run:
    id = "run_1"
    account_id = "acct_1"
    workflow_id = "wf_1"
    workflow_version_id = "wfv_1"


#: Sentinel so "no run" is expressible without a call in a default argument.
_MISSING = object()


class _Runs:
    def __init__(self, run: Any = _MISSING) -> None:
        self._run = _Run() if run is _MISSING else run

    async def get(self, run_id: str) -> Any | None:
        return self._run


class _Steps:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    async def upsert_many(self, rows: list[dict[str, Any]]) -> int:
        self.rows.extend(rows)
        return len(rows)


def _report(**overrides: Any) -> dict[str, Any]:
    """One step, shaped exactly as the engine's ``StepReport`` record serialises."""
    step = {
        "opId": "shape",
        "status": "completed",
        "startedAt": "2026-08-04T02:00:00Z",
        "completedAt": "2026-08-04T02:00:02Z",
        "durationMs": 2000,
        "output": {"result": 42},
        "error": None,
    }
    return {"steps": [{**step, **overrides}]}


@pytest.mark.asyncio
async def test_the_worker_writes_one_row_per_reported_step() -> None:
    steps = _Steps()
    worker = RunStepWriterWorker(_Queue(), runs=_Runs(), steps=steps)  # type: ignore[arg-type]

    await worker.handle({"runId": "run_1", "steps": _report()["steps"]})

    row = steps.rows[0]
    assert row["run_id"] == "run_1"
    assert row["step_id"] == "shape"
    assert row["status"] == "completed"
    assert row["output_summary_json"] == {"result": 42}
    assert row["duration_ms"] == 2000
    # Denormalised from the run so the scoreboard is queryable without a join.
    assert row["account_id"] == "acct_1"
    assert row["workflow_id"] == "wf_1"


@pytest.mark.asyncio
async def test_a_huge_step_output_is_truncated_before_it_reaches_postgres() -> None:
    steps = _Steps()
    worker = RunStepWriterWorker(_Queue(), runs=_Runs(), steps=steps)  # type: ignore[arg-type]

    await worker.handle(
        {"runId": "run_1", "steps": _report(output={"users": "u" * 50_000})["steps"]}
    )

    stored = steps.rows[0]["output_summary_json"]["users"]
    assert len(stored) < 50_000
    assert stored.endswith("…[truncated]")
    assert len(stored) <= MAX_OUTPUT_CHARS + len("…[truncated]")


@pytest.mark.asyncio
async def test_a_non_object_step_output_is_kept_rather_than_dropped() -> None:
    steps = _Steps()
    worker = RunStepWriterWorker(_Queue(), runs=_Runs(), steps=steps)  # type: ignore[arg-type]

    await worker.handle({"runId": "run_1", "steps": _report(output=[1, 2, 3])["steps"]})

    # The column is a JSON object, so a list is wrapped — losing it silently would
    # make the step look like it produced nothing.
    assert steps.rows[0]["output_summary_json"] == {"value": [1, 2, 3]}


@pytest.mark.asyncio
async def test_a_report_for_a_trimmed_run_is_dropped_not_resurrected() -> None:
    steps = _Steps()
    worker = RunStepWriterWorker(_Queue(), runs=_Runs(run=None), steps=steps)  # type: ignore[arg-type]

    await worker.handle({"runId": "gone", "steps": _report()["steps"]})

    # Retention already decided to forget this run; writing orphan step rows would
    # undo that and leave rows no query can reach.
    assert steps.rows == []


@pytest.mark.asyncio
async def test_a_failed_step_carries_its_error() -> None:
    steps = _Steps()
    worker = RunStepWriterWorker(_Queue(), runs=_Runs(), steps=steps)  # type: ignore[arg-type]

    await worker.handle(
        {"runId": "run_1", "steps": _report(status="failed", error="boom", output={})["steps"]}
    )

    assert steps.rows[0]["status"] == "failed"
    assert steps.rows[0]["error_summary"] == "boom"


def test_the_worker_consumes_the_stream_the_engine_publishes_to() -> None:
    """Producer and consumer are in different languages and repos.

    Nothing at runtime reports a mismatch — a wrongly-named stream just means the
    consumer waits forever on an empty key — so the names are asserted here and
    mirrored in the engine's own test.
    """
    assert RunStepWriterWorker.stream == RUN_STEPS == "runs:steps"
    assert RunStepWriterWorker.group == GROUP_RUN_STEP_WRITER == "run_step_writer"
