"""The app's story: what it did, and what people decided, in one list.

Two sources have to be merged because neither is complete on its own —
`product_app_run` holds every run but knows no actor, and the activity log holds
decisions but deliberately skips scheduled runs. These tests pin the properties
that make the merge trustworthy: one order, no dropped run, and no step name
reaching a screen.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.workflow_app_service.service import WorkflowAppService

LENS = {
    "out": {
        "subject": "{{$.inputs.gstin}}",
        "stages": [
            {"step": "s_run", "stage": "checked", "label": "Checked with the tax portal"},
            {"step": "s_file", "stage": "filed", "label": "Recorded"},
        ],
        "fields": {},
    },
    "in": {"actions": {}},
}

BASE = datetime(2026, 8, 20, 9, 0, tzinfo=UTC)


def _run(index: int, *, subject: str = "29AAAAA0000A1Z5", status: str = "completed",
         steps: dict[str, str] | None = None) -> Any:
    at = BASE + timedelta(minutes=index)
    return SimpleNamespace(
        id=f"parun_{index:04d}",
        run_id=f"run_{index:04d}",
        workflow_id="wf_gst",
        status=status,
        inputs={"gstin": subject} if subject else {},
        outputs={},
        step_status={
            step: {"status": state, "at": at.isoformat()}
            for step, state in (steps or {"s_run": "completed"}).items()
        },
        started_at=at,
        finished_at=at,
    )


def _event(
    index: int,
    summary: str,
    *,
    actor: str | None = "usr_priya",
    workflow_id: str | None = "wf_gst",
) -> Any:
    return SimpleNamespace(
        id=f"acte_{index:04d}",
        summary=summary,
        created_at=BASE + timedelta(minutes=index),
        workflow_id=workflow_id,
        actor_user_id=actor,
        actor_label=None,
    )


class FakeRepo:
    def __init__(self, runs: list[Any], *, lens: dict[str, Any] | None = LENS) -> None:
        self._runs = runs
        self._lens = lens
        self.app_runs_calls: list[dict[str, Any]] = []

    async def get_app(self, app_id: str, account_id: str) -> Any:
        return SimpleNamespace(id=app_id, account_id=account_id)

    async def list_sections(self, app_id: str) -> list[tuple[Any, str | None]]:
        return [
            (SimpleNamespace(id="pasec_gst", name="GST number verification"), "wf_gst"),
            # A section with no source at all — half-built, and must not crash
            # the feed or claim a workflow's runs.
            (SimpleNamespace(id="pasec_new", name="Payment run"), None),
        ]

    async def app_runs(self, workflow_ids: list[str], *, limit: int) -> list[tuple[Any, str]]:
        self.app_runs_calls.append({"workflow_ids": workflow_ids, "limit": limit})
        newest = sorted(self._runs, key=lambda r: (r.started_at, r.run_id), reverse=True)
        return [(run, run.workflow_id) for run in newest[:limit]]

    async def transformer_for(self, section_id: str) -> Any:
        return SimpleNamespace(transform=self._lens) if self._lens else None


class FakeActivity:
    def __init__(self, events: list[Any]) -> None:
        self._events = events
        self.calls: list[dict[str, Any]] = []

    async def list(self, **kwargs: Any) -> list[Any]:
        self.calls.append(kwargs)
        return self._events


def _service(repo: FakeRepo, activity: Any = None) -> WorkflowAppService:
    return WorkflowAppService(repo, activity=activity)  # type: ignore[arg-type]


async def test_runs_and_decisions_land_in_one_newest_first_list() -> None:
    repo = FakeRepo([_run(1), _run(5)])
    activity = FakeActivity([_event(3, "Switched on GST number verification")])

    feed = await _service(repo, activity).app_activity("papp_1", account_id="acct_1")

    assert [entry.kind for entry in feed] == ["run", "decision", "run"]
    assert [entry.at for entry in feed] == sorted(
        (entry.at for entry in feed), reverse=True
    )


async def test_a_run_is_named_by_its_section_and_subject() -> None:
    feed = await _service(FakeRepo([_run(1)])).app_activity("papp_1", account_id="acct_1")

    assert feed[0].summary == "GST number verification · 29AAAAA0000A1Z5"
    assert feed[0].state == "ok"
    assert feed[0].section_name == "GST number verification"
    # An app-doing-its-work line has no actor; inventing one would be a lie.
    assert feed[0].actor_user_id is None


async def test_a_run_whose_subject_does_not_resolve_still_appears() -> None:
    """The section page may skip an unplaceable run — a feed must not. A run
    that happened and cannot be labelled is exactly the one worth seeing."""
    feed = await _service(FakeRepo([_run(1, subject="")])).app_activity(
        "papp_1", account_id="acct_1"
    )

    assert len(feed) == 1
    assert feed[0].summary == "GST number verification"


async def test_a_failed_step_reads_as_needing_attention() -> None:
    repo = FakeRepo([_run(1, status="completed", steps={"s_run": "failed"})])

    feed = await _service(repo).app_activity("papp_1", account_id="acct_1")

    assert feed[0].state == "attention"


async def test_the_trail_uses_the_lens_labels_and_never_a_step_name() -> None:
    feed = await _service(FakeRepo([_run(1)])).app_activity("papp_1", account_id="acct_1")

    assert [(s.label, s.state) for s in feed[0].steps] == [
        ("Checked with the tax portal", "done"),
        # Declared but never reached — shown as upcoming rather than hidden.
        ("Recorded", "upcoming"),
    ]
    assert "s_run" not in feed[0].model_dump_json()


async def test_an_undesigned_section_still_reports_its_runs() -> None:
    """No lens yet means no subject and no milestones — but the run happened,
    so it is listed under the section's name rather than dropped."""
    feed = await _service(FakeRepo([_run(1)], lens=None)).app_activity(
        "papp_1", account_id="acct_1"
    )

    assert [(e.summary, e.steps) for e in feed] == [("GST number verification", [])]
    assert feed[0].state == "ok"


async def test_sections_without_a_workflow_are_not_queried_for_runs() -> None:
    repo = FakeRepo([])

    await _service(repo).app_activity("papp_1", account_id="acct_1")

    assert repo.app_runs_calls[0]["workflow_ids"] == ["wf_gst"]


async def test_the_feed_works_with_no_activity_log_wired() -> None:
    feed = await _service(FakeRepo([_run(1)]), activity=None).app_activity(
        "papp_1", account_id="acct_1"
    )

    assert [entry.kind for entry in feed] == ["run"]


async def test_the_limit_holds_across_both_sources() -> None:
    repo = FakeRepo([_run(i) for i in range(10)])
    activity = FakeActivity([_event(100 + i, f"Decision {i}") for i in range(10)])

    feed = await _service(repo, activity).app_activity(
        "papp_1", account_id="acct_1", limit=6
    )

    assert len(feed) == 6
    # Decisions here are newer than every run, so the cap must not be a
    # per-source cap that lets 6 runs through as well.
    assert {entry.kind for entry in feed} == {"decision"}


async def test_an_app_level_decision_carries_no_section() -> None:
    """A rename or a publish belongs to the APP, not a section — it has no
    workflow, so it must not be filed under whichever section happens to
    be first."""
    activity = FakeActivity(
        [_event(3, "Renamed the app", actor=None, workflow_id=None)]
    )

    feed = await _service(FakeRepo([]), activity).app_activity(
        "papp_1", account_id="acct_1"
    )
    entry = feed[0]

    assert entry.section_id is None
    assert entry.actor_user_id is None
    assert activity.calls[0]["app_id"] == "papp_1"
