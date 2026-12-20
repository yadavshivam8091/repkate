"""Run facts → business rows, at read time.

The behaviours run projection exists for: an in-flight run is already a row,
three runs of one workflow are three rows (never folded into one), and rows
from different workflow ERAS coexist on one board read through ONE lens.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.workflow_app_service.spec.contracts import (
    Transformer,
    TransformOut,
)
from repkate_backend.modules.workflow_app_service.spec.project import (
    row_of,
    run_facts_of,
    stage_tiles,
    state_of,
    timeline_of,
)

#: The hire-to-retire lens, v3 era: Microsoft steps long replaced by Google,
#: Gmail welcome replaced by a Slack notification.
LENS = Transformer(
    out=TransformOut(
        subject="{{$.inputs.candidate_name}}",
        title="{{$.inputs.role}}",
        stages=[
            {"step": "screen_resume", "stage": "screening", "label": "Screening done"},
            {"step": "interview", "stage": "interview", "label": "Interview done"},
            {
                "step": "create_google_account",
                "stage": "account",
                "label": "Account created",
            },
            {
                "step": "send_slack_message",
                "stage": "notified",
                "label": "Team notified",
            },
        ],
        fields={"Interviewer": "{{$.steps.interview.output.interviewer}}"},
    )
)


def _run(
    *,
    name: str,
    status: str,
    steps: dict[str, str],
    outputs: dict[str, Any] | None = None,
    run_id: str | None = None,
) -> SimpleNamespace:
    at = datetime(2026, 8, 9, 14, 2, tzinfo=UTC).isoformat()
    return SimpleNamespace(
        run_id=run_id or f"run_{name}",
        status=status,
        inputs={"candidate_name": name, "role": "Backend Eng"},
        outputs=outputs or {},
        step_status={
            step: {"status": state, "at": at} for step, state in steps.items()
        },
        started_at=datetime(2026, 8, 2, tzinfo=UTC),
        finished_at=None,
    )


# ── A run in flight is already a row ────────────────────────────────────────


def test_a_running_run_is_a_row_before_it_finishes() -> None:
    """The defect that made this design necessary: rows used to be written only
    at finalize, so a hire-to-retire run spanning months showed nothing at all
    until it ended."""
    run = _run(
        name="Ananya Rao",
        status="running",
        steps={"screen_resume": "completed", "interview": "completed"},
    )

    row = row_of(LENS, run)

    assert row is not None
    assert row.subject_key == "Ananya Rao"
    assert row.state == "pending", "in flight, not finished"
    assert row.doc["stage_label"] == "Interview done", "furthest step SO FAR"


def test_a_run_waiting_on_a_person_reads_as_pending_not_stuck() -> None:
    run = _run(name="Vikram", status="waiting", steps={"screen_resume": "completed"})

    assert state_of(run, run_facts_of(run)) == "pending"


def test_a_failed_step_needs_attention_even_when_the_run_finished() -> None:
    """The run ended, but something inside it needs a person."""
    run = _run(
        name="Divya", status="completed", steps={"screen_resume": "failed"}
    )

    assert state_of(run, run_facts_of(run)) == "attention"


def test_a_clean_finish_is_ok() -> None:
    run = _run(
        name="Vikram",
        status="completed",
        steps={"screen_resume": "completed", "send_slack_message": "completed"},
    )

    assert state_of(run, run_facts_of(run)) == "ok"


# ── Runs are never folded together ──────────────────────────────────────────


def test_three_runs_of_one_workflow_are_three_rows() -> None:
    """The fold bug this design removes: keyed by subject, three shelf counts
    of the same shelf collapsed into one row and the history was destroyed.
    Same subject, three runs, three rows."""
    runs = [
        _run(
            name="Shelf A-12",
            status="completed",
            steps={"screen_resume": "completed"},
            run_id=f"run_{index}",
        )
        for index in range(3)
    ]

    rows = [row_of(LENS, run) for run in runs]

    assert len(rows) == 3
    assert all(row is not None and row.subject_key == "Shelf A-12" for row in rows)
    # The identity that USED to dedupe these. Three rows share it and survive,
    # which is exactly what `UNIQUE(section_id, subject_key)` prevented.
    assert len({run.run_id for run in runs}) == 3


def test_a_run_whose_subject_does_not_resolve_is_skipped() -> None:
    """Skipped rather than stored under an invented key — the same rule the
    write-time model used, now applied at read."""
    run = _run(name="", status="completed", steps={})
    run.inputs = {}

    assert row_of(LENS, run) is None


# ── Eras coexist on one board, read through ONE lens ────────────────────────


def test_an_old_era_row_falls_back_to_the_deepest_shared_milestone() -> None:
    """A v1 (Microsoft) run read through the v3 lens: its step ids for account
    creation and welcome no longer appear in the lens, so it settles at
    "Interview done" — true, and never claiming a milestone it did not reach."""
    v1_run = _run(
        name="Ravi Kumar",
        status="completed",
        steps={
            "screen_resume": "completed",
            "interview": "completed",
            "create_ms_account": "completed",
            "send_outlook_welcome": "completed",
        },
    )

    row = row_of(LENS, v1_run)

    assert row is not None
    assert row.doc["stage_label"] == "Interview done"
    assert row.state == "ok", "the run really did finish cleanly"


def test_a_surviving_step_id_carries_an_older_row_one_stage_deeper() -> None:
    """v2 (Google + Gmail): `create_google_account` survived into v3's rules,
    so a v2 row reads one milestone deeper than a v1 row."""
    v2_run = _run(
        name="Sanjay Patel",
        status="completed",
        steps={
            "screen_resume": "completed",
            "interview": "completed",
            "create_google_account": "completed",
            "send_gmail_welcome": "completed",
        },
    )

    row = row_of(LENS, v2_run)

    assert row is not None
    assert row.doc["stage_label"] == "Account created"


def test_a_binding_an_old_run_never_ran_reads_blank_not_wrong() -> None:
    """Resolution is total: a field bound to a step this era never had is an
    empty cell, never an invented value."""
    v1_run = _run(
        name="Ravi Kumar", status="completed", steps={"screen_resume": "completed"}
    )

    row = row_of(LENS, v1_run)

    assert row is not None
    assert "Interviewer" not in row.doc["fields"]


def test_a_current_era_run_fills_its_fields() -> None:
    run = _run(
        name="Vikram Shah",
        status="completed",
        steps={"interview": "completed"},
        outputs={"interview": {"interviewer": "Karan"}},
    )

    row = row_of(LENS, run)

    assert row is not None
    assert row.doc["fields"]["Interviewer"] == "Karan"


# ── The expanded row ────────────────────────────────────────────────────────


def test_the_timeline_shows_every_milestone_with_upcoming_ones_marked() -> None:
    """Structure from the lens, completion from the run — and never a step
    name, which is machine vocabulary."""
    run = _run(
        name="Ananya",
        status="running",
        steps={"screen_resume": "completed", "interview": "completed"},
    )

    timeline = timeline_of(LENS, run)

    assert [entry["label"] for entry in timeline] == [
        "Screening done",
        "Interview done",
        "Account created",
        "Team notified",
    ]
    assert [entry["state"] for entry in timeline] == [
        "done",
        "done",
        "upcoming",
        "upcoming",
    ]
    assert timeline[0]["at"] is not None, "a timeline without dates is half a timeline"


def test_a_failed_step_is_marked_failed_in_the_timeline() -> None:
    run = _run(name="Divya", status="failed", steps={"screen_resume": "failed"})

    assert timeline_of(LENS, run)[0]["state"] == "failed"


# ── Tiles ───────────────────────────────────────────────────────────────────


def test_stage_tiles_are_named_through_the_lens() -> None:
    """Every declared stage, in the lens's own order, counts filled in."""
    tiles = stage_tiles(LENS, {"interview": 12, "send_slack_message": 3})

    assert tiles == [
        {"label": "Screening done", "count": 0},
        {"label": "Interview done", "count": 12},
        {"label": "Account created", "count": 0},
        {"label": "Team notified", "count": 3},
    ]


def test_a_step_the_lens_does_not_name_is_dropped_from_tiles() -> None:
    """Never shown under a machine name — an unnamed step is not a milestone.

    `internal_cleanup_step` has forty rows behind it and appears nowhere."""
    tiles = stage_tiles(LENS, {"interview": 12, "internal_cleanup_step": 40})

    assert [tile["label"] for tile in tiles] == [
        "Screening done",
        "Interview done",
        "Account created",
        "Team notified",
    ]
    assert {tile["label"]: tile["count"] for tile in tiles}["Interview done"] == 12


def test_a_stage_nothing_has_reached_is_still_shown() -> None:
    """A pipeline that hides its empty stages describes a different pipeline on
    a quiet week — and it is why an app's own page showed fewer stages than its
    marketplace listing, which has no runs at all."""
    tiles = stage_tiles(LENS, {})

    assert [tile["count"] for tile in tiles] == [0, 0, 0, 0]
