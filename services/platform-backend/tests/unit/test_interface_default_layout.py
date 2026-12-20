"""A section with no authored layout renders today's fixed skeleton, said in
the grammar — and every existing spec still validates unchanged."""

from __future__ import annotations

from repkate_backend.modules.workflow_app_service.spec.contracts import (
    ActionSpec,
    FieldSpec,
    FormField,
    RowAction,
    StageRule,
    TableView,
    Tile,
    TrackerSection,
    Transformer,
    TransformOut,
    UtilitySection,
)
from repkate_backend.modules.workflow_app_service.spec.layout import default_interface
from repkate_backend.modules.workflow_app_service.spec.validate import (
    section_facts,
    validate_interface,
)

COLUMNS = [
    FieldSpec(name="subject", label="Client", kind="subject"),
    FieldSpec(name="amount", label="Amount", kind="currency"),
    FieldSpec(name="state", label="Status", kind="state"),
]


def _tracker() -> tuple[TrackerSection, Transformer]:
    section = TrackerSection(
        entity_label="Invoice",
        tiles=[Tile(label="All", value="count(rows)"), Tile(label="Needs you", value="count(rows[attention])", tone="warn")],
        collection=TableView(columns=COLUMNS, actions=[RowAction(id="remind", label="Send reminder", opens="confirm")]),
        action=ActionSpec(label="Add invoice", fields=[FormField(name="gstin", label="GSTIN")]),
    )
    transformer = Transformer(out=TransformOut(
        subject="{{$.inputs.gstin}}",
        stages=[StageRule(step="s1", stage="sent", label="Sent"), StageRule(step="s2", stage="paid", label="Paid")],
        fields={"amount": "{{$.steps.s1.output.amount}}"},
    ))
    return section, transformer


def test_tracker_default_is_tiles_then_stages_then_table_then_form() -> None:
    section, transformer = _tracker()
    interface = default_interface(section, transformer, part="Invoices")
    layout = interface.layout
    assert layout.elements["page"].children == ["tiles", "stages", "collection", "form"]
    assert [layout.elements[c].type for c in layout.elements["tiles"].children] == ["Stat", "Stat"]
    assert interface.sources["tile_1"].where[0].value == "attention"
    table = layout.elements["collection"]
    assert table.type == "Table" and table.props.columns == ["subject", "amount", "state"]
    assert table.props.actions[0].press.confirm.title == "Send reminder?"
    assert layout.elements["form"].on["submit"].params.part == "Invoices"


def test_utility_default_is_form_then_history_timeline() -> None:
    section = UtilitySection(
        entity_label="Filing",
        form=ActionSpec(label="File return", fields=[FormField(name="gstin", label="GSTIN")]),
        history=TableView(columns=[FieldSpec(name="subject", label="Client", kind="subject")]),
    )
    interface = default_interface(section, Transformer(out=TransformOut(subject="{{$.inputs.gstin}}")), part="Filings")
    assert interface.layout.elements["page"].children == ["form", "history"]
    assert interface.layout.elements["history"].type == "Timeline"


def test_default_layout_passes_the_validator_against_its_own_facts() -> None:
    section, transformer = _tracker()
    facts = section_facts(section, transformer, name="Invoices",
                          parts=[{"name": "Invoices", "inputs": ["gstin"]}])
    review = validate_interface(default_interface(section, transformer, part="Invoices"), facts)
    assert review.notes == []


def test_existing_specs_without_layout_still_parse_and_dump_unchanged() -> None:
    section, _ = _tracker()
    dumped = section.model_dump(mode="json", by_alias=True)
    assert dumped["layout"] is None and dumped["sources"] == {} and dumped["detail"] is None
    assert TrackerSection.model_validate(dumped) == section
    assert all(c.set_by == "automation" for c in COLUMNS)
