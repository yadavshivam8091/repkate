"""An app screen never speaks machine.

The gate every phase must pass: open any app screen — zero run ids, step names,
workflow names, or machine statuses. If a user can tell it is built on
workflows, the phase failed whatever else it shipped.

Pinned at the SHAPES, because that is where a leak would enter: a field added
to a renderer-facing model is how "run_id" ends up on a screen six months from
now, and nobody reviewing that diff would notice.

Deliberately NOT covered here: `SetupSectionOut` (platform chrome — setup is
where connecting an account and editing steps are exactly the right words) and
`SectionViewOut.spec`, which carries binding paths but is consumed by the Next
server and never crosses to the browser.
"""

from __future__ import annotations

import pytest

from repkate_backend.modules.workflow_app_service.schemas import (
    AppRecordOut,
    InboxItemOut,
    SectionViewOut,
    SetupSectionOut,
)

#: Words that mean the machine, not the job. A renderer-facing field whose name
#: contains one of these is the leak.
MACHINE_WORDS = ("run", "step", "workflow", "capability", "version", "op_id", "binding")

RENDERER_FACING = (AppRecordOut, InboxItemOut)


@pytest.mark.parametrize("model", RENDERER_FACING, ids=lambda m: m.__name__)
def test_nothing_a_renderer_receives_is_named_after_the_machine(model: type) -> None:
    leaked = [
        name
        for name in model.model_fields
        if any(word in name.lower() for word in MACHINE_WORDS)
    ]

    assert leaked == [], (
        f"{model.__name__} would put {leaked} in front of a user. An app shows "
        f"what happened to a prospect or an invoice, never what happened in a run."
    )


def test_a_row_is_identified_by_its_subject() -> None:
    """`subject` is the whole identity — an email, an order id, a GSTIN. There
    is no id field to fall back on, so a row that cannot name its subject cannot
    be rendered at all, which is the correct failure."""
    assert "subject" in AppRecordOut.model_fields
    assert AppRecordOut.model_fields["subject"].is_required()


def test_the_inbox_speaks_five_words_not_seven_machine_types() -> None:
    """`kind` is a closed set the renderer switches on. The machine's own
    interaction types (`browser_takeover`, `missing_requirements`, …) are mapped
    before they reach here, and anything unmappable is dropped rather than shown
    in words nobody recognises."""
    assert "kind" in InboxItemOut.model_fields
    assert "interaction_type" not in InboxItemOut.model_fields


def test_the_platform_surfaces_may_still_name_a_workflow() -> None:
    """The rule is about APP screens, not every screen. Setup is platform
    chrome, and telling someone to connect Gmail for 'Filings' is only possible
    if that surface may name the thing it is connecting."""
    assert "workflow_id" in SetupSectionOut.model_fields
    # And the section view carries the spec the SERVER renders from — it is the
    # RSC boundary, not this shape, that keeps it out of the browser.
    assert "spec" in SectionViewOut.model_fields


# ── Presentation is not data ────────────────────────────────────────────────


def test_a_column_joins_on_name_and_displays_a_label() -> None:
    """The P1′ criterion: editing a spec re-renders without touching stored data.

    It holds because the two are different fields. `FieldSpec.name` is the key
    a stored row is looked up by (`record.fields[name]`); `FieldSpec.label` is
    what a person reads. Rename a column, reorder them, drop one — the rows are
    untouched and the next render just says something different.

    Were the lookup keyed by the label, every relabel would orphan every stored
    value and need a data migration to fix.
    """
    from repkate_backend.modules.workflow_app_service.spec.contracts import FieldSpec

    fields = FieldSpec.model_fields
    assert {"name", "label", "kind"} <= set(fields)
    assert fields["name"].is_required(), "the join key cannot be optional"
    assert fields["label"].is_required(), "a column always reads as something"


def test_stored_field_keys_come_from_the_transformer_not_the_section() -> None:
    """`TransformOut.fields` is `name → binding path` — the WRITE side names the
    keys. The section spec (`FieldSpec`, the read side) only decides which of
    them to show and what to call them."""
    from repkate_backend.modules.workflow_app_service.spec.contracts import TransformOut

    assert "fields" in TransformOut.model_fields
    # dict[str, str]: name → ref. A dict[str, FieldSpec] here would couple the
    # stored row to its presentation.
    annotation = str(TransformOut.model_fields["fields"].annotation)
    assert "str" in annotation and "FieldSpec" not in annotation
