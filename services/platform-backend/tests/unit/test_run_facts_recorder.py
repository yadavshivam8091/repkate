"""The app's copy of run facts, fed from both delivery planes.

Contract this must never break: it is fire-and-forget from the runs service, so
nothing here may raise into a run; and it writes ONCE per run however many
sections read it.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_app_service.spec.run_facts import RunFactsRecorder


class FakeRepo:
    def __init__(self, *, watched: bool = True) -> None:
        self._watched = watched
        self.started: list[dict[str, Any]] = []
        self.steps: list[dict[str, Any]] = []
        self.finished: list[dict[str, Any]] = []
        self.watch_queries = 0

    async def workflow_ids_with_sections(self, workflow_id: str) -> bool:
        self.watch_queries += 1
        return self._watched

    async def start_run(self, **kwargs: Any) -> None:
        self.started.append(kwargs)

    async def record_step(self, **kwargs: Any) -> None:
        self.steps.append(kwargs)

    async def finish_run(self, **kwargs: Any) -> None:
        self.finished.append(kwargs)


class FakeRuns:
    """The finish report: every step's output summary, in one batch."""

    def __init__(self, steps: list[Any] | None = None, status: str = "completed") -> None:
        self._steps = steps or []
        self._status = status

    async def get_run_detail(self, *, run_id: str, account_id: str) -> tuple[Any, Any]:
        return type("Run", (), {"status": self._status})(), None

    async def list_run_steps(self, *, run_id: str, account_id: str) -> list[Any]:
        return self._steps


def _step(step_id: str, output: dict[str, Any]) -> Any:
    return type("Step", (), {"step_id": step_id, "output_summary_json": output})()


async def _start(recorder: RunFactsRecorder, workflow_id: str = "wf_1") -> None:
    await recorder.run_started(
        run_id="run_1",
        account_id="acct_1",
        workflow_id=workflow_id,
        workflow_version_id="wfv_1",
        inputs={"candidate_name": "Ravi"},
    )


async def test_a_run_is_recorded_the_moment_it_starts() -> None:
    """Not at finalize — that is the defect run projection exists to fix."""
    repo = FakeRepo()

    await _start(RunFactsRecorder(repo))  # type: ignore[arg-type]

    assert repo.started[0]["run_id"] == "run_1"
    assert repo.started[0]["inputs"] == {"candidate_name": "Ravi"}


async def test_a_workflow_no_app_reads_is_not_recorded() -> None:
    repo = FakeRepo(watched=False)

    await _start(RunFactsRecorder(repo))  # type: ignore[arg-type]

    assert repo.started == []


async def test_the_watched_answer_is_cached_across_a_run_s_many_events() -> None:
    """A run reports many frames and the answer changes only when an app is
    composed — asking per frame would be pure waste."""
    repo = FakeRepo()
    recorder = RunFactsRecorder(repo)  # type: ignore[arg-type]

    await _start(recorder)
    await _start(recorder)
    await recorder.run_finalized(
        run_id="run_1",
        account_id="acct_1",
        workflow_id="wf_1",
        workflow_version_id="wfv_1",
    )

    assert repo.watch_queries == 1


async def test_a_newly_composed_app_is_picked_up_without_a_restart() -> None:
    """A permanent negative cache would strand a workflow attached to an app
    after this process started."""
    repo = FakeRepo(watched=False)
    recorder = RunFactsRecorder(repo)  # type: ignore[arg-type]

    await _start(recorder)
    assert repo.started == []

    # Time passes and an app is composed over this workflow.
    recorder._unwatched_at["wf_1"] = 0.0  # expire the negative
    repo._watched = True

    await _start(recorder)

    assert len(repo.started) == 1
    assert repo.watch_queries == 2


async def test_step_outcomes_merge_as_they_land() -> None:
    repo = FakeRepo()
    recorder = RunFactsRecorder(repo)  # type: ignore[arg-type]

    await recorder.run_step_reported(run_id="run_1", step_id="interview", status="completed")

    assert repo.steps[0]["step_id"] == "interview"
    assert repo.steps[0]["status"] == "completed"
    assert repo.steps[0]["at"] is not None, "an expanded row needs WHEN"


async def test_step_events_need_no_watched_check() -> None:
    """The row's own absence is the filter — and the frame does not carry a
    workflow id to check against anyway."""
    repo = FakeRepo(watched=False)
    recorder = RunFactsRecorder(repo)  # type: ignore[arg-type]

    await recorder.run_step_reported(run_id="run_1", step_id="s1", status="completed")

    assert len(repo.steps) == 1
    assert repo.watch_queries == 0


async def test_outputs_arrive_in_the_finish_report() -> None:
    """The live plane carries status only; outputs come in one batch at the end."""
    runs = FakeRuns([_step("interview", {"interviewer": "Meera"})])
    repo = FakeRepo()
    recorder = RunFactsRecorder(repo, runs=runs)  # type: ignore[arg-type]

    await recorder.run_finalized(
        run_id="run_1",
        account_id="acct_1",
        workflow_id="wf_1",
        workflow_version_id="wfv_1",
    )

    assert repo.finished[0]["outputs"] == {"interview": {"interviewer": "Meera"}}
    assert repo.finished[0]["status"] == "completed"


async def test_an_unreadable_run_is_still_marked_finished() -> None:
    """Left looking in-flight forever would be worse than a row with no
    output-bound fields."""

    class Exploding:
        async def get_run_detail(self, **kwargs: Any) -> Any:
            raise RuntimeError("runs service is down")

        async def list_run_steps(self, **kwargs: Any) -> Any:
            raise RuntimeError("runs service is down")

    repo = FakeRepo()
    recorder = RunFactsRecorder(repo, runs=Exploding())  # type: ignore[arg-type]

    await recorder.run_finalized(
        run_id="run_1",
        account_id="acct_1",
        workflow_id="wf_1",
        workflow_version_id="wfv_1",
    )

    assert repo.finished[0]["status"] == "completed"
    assert repo.finished[0]["outputs"] == {}
