"""Output collector — run post-processing folded into the execution module. Persists a run's produced outputs (artifact references — download-first) + summary into"""

from __future__ import annotations

from ..ports import ExecutionResult
from ..repositories import WorkflowRunResultRepository


class OutputCollector:
    def __init__(self, results: WorkflowRunResultRepository) -> None:
        self._results = results

    async def collect(
        self, *, run_id: str, account_id: str, result: ExecutionResult
    ) -> None:
        _ = account_id  # result row already exists for this run; scoped via run_id.
        await self._results.update_for_run(
            run_id,
            outputs_json=list(result.outputs),
            summary_json=dict(result.summary),
        )
