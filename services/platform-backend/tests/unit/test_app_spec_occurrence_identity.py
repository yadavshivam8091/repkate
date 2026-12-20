"""Record-less work (a scheduled summary) keys its rows on the occurrence: each
time it ran is one row, so a utility section lays out instead of failing."""

from __future__ import annotations

from types import SimpleNamespace

from repkate_backend.modules.workflow_app_service.spec.apply import (
    OCCURRENCE_REF,
    RunFacts,
    build_row,
    resolve,
)
from repkate_backend.modules.workflow_app_service.spec.contracts import (
    Transformer,
    TransformOut,
)
from repkate_backend.modules.workflow_app_service.spec.project import row_of
from repkate_backend.modules.workflow_app_service.spec.service import SectionDesignService
from repkate_backend.modules.workflow_service.app_spec.derive import utility_subject_candidates
from repkate_backend.modules.workflow_service.app_spec.facts import build_facts_sheet

CRON = {"triggers": [{"id": "t1", "capabilityRef": "logic.schedule.cron"}], "steps": []}


def test_a_schedule_with_no_record_offers_the_occurrence_as_identity() -> None:
    facts = build_facts_sheet(CRON, {})
    assert utility_subject_candidates(facts, []) == [OCCURRENCE_REF]


def test_an_event_workflow_keeps_its_own_identity() -> None:
    facts = build_facts_sheet(CRON, {})
    assert utility_subject_candidates(facts, ["{{$.steps.x.output.id}}"]) == [
        "{{$.steps.x.output.id}}"
    ]


def test_the_occurrence_resolves_to_the_run_id() -> None:
    facts = RunFacts(inputs={}, outputs={}, step_status={}, occurrence_id="run_1")
    assert resolve(OCCURRENCE_REF, facts) == "run_1"
    assert resolve("{{$.occurrence.other}}", facts) is None
    assert resolve(OCCURRENCE_REF, RunFacts(inputs={}, outputs={}, step_status={})) is None


def test_each_run_becomes_one_row() -> None:
    transformer = Transformer(out=TransformOut(subject=OCCURRENCE_REF))
    run = SimpleNamespace(
        run_id="run_9", inputs={}, outputs={}, step_status={}, status="completed"
    )
    row = row_of(transformer, run)
    assert row is not None and row.subject_key == "run_9"
    assert build_row(transformer, RunFacts(inputs={}, outputs={}, step_status={})) is None


def test_the_floor_lays_out_a_record_less_utility() -> None:
    designed = SectionDesignService(author_agent=None).from_facts(
        section_name="Friday summary",
        facts={
            "archetype": "utility",
            "subject_candidates": [OCCURRENCE_REF],
            "bindable_paths": {},
            "all_inputs": [],
            "steps_that_could_be_stages": [],
        },
    )
    assert designed.section.archetype == "utility"
    assert designed.transformer.out.subject == OCCURRENCE_REF
    assert designed.section.history.columns[0].label == "When it ran"
