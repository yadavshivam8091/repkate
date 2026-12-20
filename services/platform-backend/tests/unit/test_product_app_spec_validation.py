"""A frozen spec gets the same check as an authored one.

The agent builds the form from the workflow's declared inputs, so its output
cannot name one that doesn't exist. A hand-written template spec can — and it
is the one nobody re-reads once the workflow moves on.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_app_service.spec.contracts import (
    ActionSpec,
    FieldSpec,
    FormField,
    TableView,
    Transformer,
    TransformOut,
    UtilitySection,
)
from repkate_backend.modules.workflow_app_service.spec.service import (
    SectionDesignError,
    SectionDesignService,
)
from repkate_backend.modules.workflow_app_service.spec.validate import validate_section

FACTS: dict[str, Any] = {
    "archetype": "utility",
    "all_inputs": [{"name": "gstin", "type": "string", "label": "GSTIN"}],
    "subject_candidates": ["{{$.inputs.gstin}}"],
    "bindable_paths": {},
    "steps_that_could_be_stages": [],
    "steps_producing_files": [],
}


def _section(field_name: str) -> UtilitySection:
    return UtilitySection(
        entity_label="Filing",
        form=ActionSpec(label="File return", fields=[FormField(name=field_name, label="GSTIN")]),
        history=TableView(
            columns=[FieldSpec(name="subject", label="Client", kind="subject")],
            empty_label="Nothing filed yet.",
        ),
    )


def _transformer() -> Transformer:
    return Transformer(out=TransformOut(subject="{{$.inputs.gstin}}"))


def test_a_form_field_the_workflow_does_not_accept_is_a_problem() -> None:
    problems = validate_section(_section("gst_number"), _transformer(), facts=FACTS)

    assert [problem.code for problem in problems] == ["unknown_input"]


def test_the_form_the_agent_would_build_passes() -> None:
    assert validate_section(_section("gstin"), _transformer(), facts=FACTS) == []


async def test_a_frozen_template_spec_is_validated_before_it_is_copied() -> None:
    frozen = {
        "section": _section("gst_number").model_dump(mode="json", by_alias=True),
        "transformer": _transformer().model_dump(mode="json", by_alias=True),
    }

    with pytest.raises(SectionDesignError, match="no longer matches"):
        await SectionDesignService(None).design(
            section_name="Filings", facts=FACTS, template_app_spec=frozen
        )


async def test_a_matching_frozen_spec_is_still_copied_without_a_model() -> None:
    frozen = {
        "section": _section("gstin").model_dump(mode="json", by_alias=True),
        "transformer": _transformer().model_dump(mode="json", by_alias=True),
    }

    # No author agent wired at all — a copy must never need one.
    designed = await SectionDesignService(None).design(
        section_name="Filings", facts=FACTS, template_app_spec=frozen
    )

    assert designed.source == "template"
