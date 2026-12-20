"""SectionDesignService retries a validation failure with feedback before
giving up — "repair ≤ 3" from the P4 plan — and offers prior art on every
attempt so a redesign doesn't relabel things for no reason.
"""

from __future__ import annotations

from typing import Any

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
    MAX_REPAIR_ATTEMPTS,
    SectionDesignService,
)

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


#: References a form field the workflow does not declare — the "unknown_input"
#: problem, same one `test_product_app_spec_validation.py` pins directly.
_BAD = (_section("gst_number"), _transformer())
_GOOD = (_section("gstin"), _transformer())


class _ScriptedAuthor:
    """Returns one scripted output per call, in order — stands in for the
    model without a real LLM call."""

    def __init__(self, outputs: list[tuple[Any, Transformer]]) -> None:
        self._outputs = list(outputs)
        self.calls: list[dict[str, Any]] = []

    async def author(
        self,
        *,
        facts: dict[str, Any],
        section_name: str,
        prior_spec: dict[str, Any] | None = None,
        feedback: str | None = None,
        planned_spec: dict[str, Any] | None = None,
    ) -> tuple[Any, Transformer]:
        self.calls.append({"prior_spec": prior_spec, "feedback": feedback})
        return self._outputs.pop(0)


async def test_a_rejected_attempt_is_repaired_with_feedback() -> None:
    author = _ScriptedAuthor([_BAD, _GOOD])

    designed = await SectionDesignService(author).design(section_name="Filings", facts=FACTS)

    assert designed.source == "authored"
    assert len(author.calls) == 2
    assert author.calls[0]["feedback"] is None
    assert author.calls[1]["feedback"] is not None
    assert "unknown_input" in author.calls[1]["feedback"]


async def test_the_attempt_budget_ends_in_the_floor_not_a_blank_section() -> None:
    """Three attempts and still not converging. Raising left the section with no
    spec at all, and the registry renders NOTHING for a spec-less section — so a
    model having a bad day showed a person a blank panel where their work should
    be. Now it falls to the deterministic floor: plain labels, every column,
    `derived` recorded so a later pass knows to author it properly."""
    author = _ScriptedAuthor([_BAD] * MAX_REPAIR_ATTEMPTS)

    designed = await SectionDesignService(author).design(section_name="Filings", facts=FACTS)

    # The budget is still respected — the floor is a fallback, not a shortcut.
    assert len(author.calls) == MAX_REPAIR_ATTEMPTS
    assert designed.source == "derived"
    assert designed.section.entity_label == "Record"


async def test_with_no_model_at_all_the_floor_is_the_whole_answer() -> None:
    """A capability-backed section never needs a model: its schema is the whole
    story. This is also what keeps every section renderable with no LLM key."""
    designed = await SectionDesignService(None).design(section_name="Filings", facts=FACTS)

    assert designed.source == "derived"
    # Derived from the facts, so the form only asks what the workflow accepts.
    assert [field.name for field in designed.section.form.fields] == ["gstin"]


async def test_prior_spec_is_offered_to_every_attempt() -> None:
    author = _ScriptedAuthor([_GOOD])
    prior = {"entity_label": "Filing"}

    await SectionDesignService(author).design(
        section_name="Filings", facts=FACTS, prior_spec=prior
    )

    assert author.calls[0]["prior_spec"] == prior
