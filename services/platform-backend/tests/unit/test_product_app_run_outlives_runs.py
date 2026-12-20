"""An app's history outlives the runs that produced it.

The P1′ criterion, pinned structurally rather than by driving a delete.
Retention keeps the last 50 runs per workflow and drops the rest, and a user
may delete a run outright. If the app's copy went with it, the app would
quietly lose its history and the user would be told nothing.

`run_id` is a soft reference — a plain string column with NO foreign key,
precisely so no run deletion can cascade into the app's facts, and the
retention worker touches only run-owned tables.

Rewritten 2026-08-15 for run projection (`RUN_PROJECTION.md`). The previous
version of this file pinned the opposite identity — `(section_id, subject_key)`,
one folded row per subject — and argued "key it by run and an app becomes a
run list with nicer words". Working hire-to-retire and inventory through that
model showed it destroyed history: three shelf counts folded into one row, and
nothing appeared at all until a run FINISHED. A row is now one run.
"""

from __future__ import annotations

from repkate_backend.modules.workflow_app_service.models import ProductAppRun


def test_the_row_holds_no_foreign_key_into_any_run_table() -> None:
    """A FK here — even ON DELETE SET NULL — would tie the app's durability to
    the run table's retention policy. The column is deliberately unconstrained."""
    columns = ProductAppRun.__table__.columns

    assert columns["run_id"].foreign_keys == set(), (
        "product_app_run must not reference a run table: retention would then "
        "delete the app's history behind the user's back"
    )
    assert not columns["run_id"].nullable, "the run IS this row's identity"


def test_nothing_the_table_holds_belongs_to_any_section() -> None:
    """Facts are section-agnostic ON PURPOSE.

    One workflow can feed sections in several apps, each binding different
    meaning through its own lens — HR reads a run as a candidate, the founder
    reads the same run as a role. A section_id here would force one reading;
    a stored subject or stage would bake one lens into shared facts.
    """
    columns = ProductAppRun.__table__.columns

    assert "section_id" not in columns
    for lens_output in ("subject_key", "subject", "stage", "state", "doc"):
        assert lens_output not in columns, (
            f"{lens_output!r} is produced by a lens at READ time; storing it "
            "would make these facts wrong for every other section"
        )


def test_the_row_is_keyed_by_its_run() -> None:
    """`run_id` unique is the identity: a second run APPENDS a row rather than
    overwriting an earlier one. Fold by subject instead and three stock counts
    of the same shelf collapse into one, destroying the history a log exists
    to keep."""
    unique = {
        tuple(column.name for column in constraint.columns)
        for constraint in ProductAppRun.__table__.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    }

    assert ("run_id",) in unique


def test_it_carries_everything_the_read_time_transform_needs() -> None:
    """`build_row` takes exactly `inputs`, `outputs` and `step_status`. If a
    column here drifted from that shape, every row would render blank."""
    columns = ProductAppRun.__table__.columns

    for fact in ("inputs", "outputs", "step_status"):
        assert fact in columns
        assert not columns[fact].nullable, "a missing map would break resolution"

    # The era that ran: which workflow version's step ids these keys belong to.
    assert "workflow_version_id" in columns
