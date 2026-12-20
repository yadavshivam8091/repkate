"""Recipes make the three §2 apps genuinely different, and everything they
emit survives the validator untouched."""

from __future__ import annotations

import pytest

from repkate_backend.modules.workflow_app_service.spec.grammar.facts import SectionFacts
from repkate_backend.modules.workflow_app_service.spec.grammar.recipes import (
    RECIPES,
    choose,
    recipes_for,
)
from repkate_backend.modules.workflow_app_service.spec.validate import validate_interface

LEADS = SectionFacts(
    section="Leads", entity="Lead",
    columns=[
        {"name": "subject", "label": "Lead", "kind": "subject"},
        {"name": "contact", "label": "Contact", "kind": "phone", "set_by": "person"},
        {"name": "owner", "label": "Owner", "kind": "person", "set_by": "person"},
        {"name": "source", "label": "Source", "kind": "badge", "set_by": "person"},
        {"name": "last_follow_up", "label": "Last follow-up", "kind": "timestamp"},
    ],
    stages=["New", "Contacted", "Won"], stages_set_by="person",
    parts=[{"name": "Follow-up reminder", "inputs": ["contact"]}, {"name": "Monday summary"}],
    has_store=True,
)
ORDERS = SectionFacts(
    section="Purchase orders", entity="Purchase order",
    columns=[
        {"name": "subject", "label": "PO", "kind": "subject"},
        {"name": "supplier", "label": "Supplier", "kind": "reference"},
        {"name": "amount", "label": "Amount", "kind": "currency"},
        {"name": "due", "label": "Due", "kind": "timestamp"},
        {"name": "lines", "label": "Line items", "kind": "table"},
        {"name": "pdf", "label": "PDF", "kind": "link"},
        {"name": "received", "label": "Received", "kind": "badge", "set_by": "person"},
    ],
    stages=["Received", "Approved", "Paid"], stages_set_by="person",
    parts=[{"name": "Email supplier", "inputs": ["supplier"]}, {"name": "Friday summary"}],
    has_store=True, has_attachments=True,
)
COMPLAINTS = SectionFacts(
    section="Complaints", entity="Complaint",
    columns=[
        {"name": "subject", "label": "Complaint", "kind": "subject"},
        {"name": "customer", "label": "Customer", "kind": "person"},
        {"name": "channel", "label": "Channel", "kind": "badge"},
        {"name": "assignee", "label": "Assignee", "kind": "person", "set_by": "person"},
        {"name": "sla_at", "label": "SLA by", "kind": "timestamp"},
        {"name": "notes", "label": "Notes", "kind": "text", "set_by": "person"},
    ],
    parts=[{"name": "Reply to customer", "inputs": ["customer"]}, {"name": "Escalate", "inputs": ["subject"]}],
    has_store=True,
)


@pytest.mark.parametrize("facts", [LEADS, ORDERS, COMPLAINTS], ids=["leads", "orders", "complaints"])
@pytest.mark.parametrize("recipe", sorted(RECIPES))
def test_every_recipe_yields_a_layout_the_validator_keeps_whole(recipe: str, facts: SectionFacts) -> None:
    interface = recipes_for(recipe, facts)
    review = validate_interface(interface, facts)
    assert review.notes == []
    assert review.interface == interface


def _types(interface) -> list[str]:
    layout = interface.layout
    return [layout.elements[c].type for c in layout.elements[layout.root].children]


def test_the_three_apps_compose_differently() -> None:
    pipeline = _types(recipes_for("pipeline", LEADS))
    ledger = _types(recipes_for("ledger", ORDERS))
    desk = _types(recipes_for("desk", COMPLAINTS))
    assert pipeline[:3] == ["Row", "Stages", "Board"]
    assert ledger[:4] == ["Row", "Table", "Button", "Trend"], "the bulk button sits under its table"
    assert desk[:3] == ["Queue", "Row", "Tabs"]
    assert len({tuple(pipeline), tuple(ledger), tuple(desk)}) == 3


def test_ledger_sums_the_currency_and_flags_late() -> None:
    interface = recipes_for("ledger", ORDERS)
    assert interface.sources["open_value"].fn == "sum" and interface.sources["open_value"].field == "amount"
    assert interface.sources["late"].where[0].kind == "lt" and interface.sources["late"].where[0].value == "today"
    assert "amount" in interface.layout.elements["table"].props.columns
    assert interface.detail.subtables == ["lines"] and interface.detail.attachments is True


def test_desk_breaches_on_the_sla_timestamp() -> None:
    interface = recipes_for("desk", COMPLAINTS)
    breached = interface.sources["breached"].where[0]
    assert breached.kind == "older_than" and breached.field == "sla_at" and breached.than == "24h"
    assert interface.layout.state == {"/tab": "open"}


def test_recipes_only_emit_what_the_facts_can_feed() -> None:
    bare = SectionFacts(section="Alerts", entity="Alert", columns=[{"name": "subject", "label": "Alert", "kind": "subject"}])
    for recipe in RECIPES:
        interface = recipes_for(recipe, bare)
        assert validate_interface(interface, bare).notes == []
        assert not any(e.type in {"Trend", "Breakdown", "Stages", "Form"} for e in interface.layout.elements.values())


def test_choice_without_a_hint_follows_the_facts() -> None:
    assert choose(ORDERS) == "ledger" and choose(LEADS) == "pipeline" and choose(COMPLAINTS) == "desk"
    assert recipes_for("nonsense", LEADS) == recipes_for("pipeline", LEADS)


def _presses(items) -> list[tuple[str, str]]:
    """(verb, what it touches) for every row action."""
    return [(i.press.action, getattr(i.press.params, "field", "")) for i in items]


def test_every_column_people_own_gets_a_way_to_change_it() -> None:
    interface = recipes_for("pipeline", LEADS)

    detail = _presses(interface.detail.actions)
    assert ("edit", "contact") in detail and ("edit", "owner") in detail
    assert ("move_stage", "") in detail
    assert [i.label for i in interface.detail.actions if i.press.action == "edit"] == [
        "Change contact", "Change owner", "Change source"
    ]
    edit = next(i for i in interface.detail.actions if i.press.action == "edit")
    assert [(a.name, a.kind) for a in edit.press.ask] == [("contact", "text")]
    board = interface.layout.elements["board"]
    assert ("move_stage", "") in _presses(board.props.actions)
    assert board.on["move"].action == "move_stage"


def test_nothing_is_offered_that_the_facts_do_not_justify() -> None:
    no_store = LEADS.model_copy(update={"has_store": False})
    automation = COMPLAINTS.model_copy(
        update={"columns": [c.model_copy(update={"set_by": "automation"}) for c in COMPLAINTS.columns]}
    )

    assert not [a for a in _presses(recipes_for("pipeline", no_store).detail.actions)
                if a[0] in {"edit", "move_stage"}]
    assert not [a for a in _presses(recipes_for("desk", automation).detail.actions)
                if a[0] in {"edit", "move_stage"}]
    # Stages set by the automation are the automation's to move, store or not.
    machine_stages = LEADS.model_copy(update={"stages_set_by": "automation"})
    assert ("move_stage", "") not in _presses(recipes_for("pipeline", machine_stages).detail.actions)


def test_a_stage_move_asks_which_stage_from_the_ones_that_exist() -> None:
    move = next(i for i in recipes_for("pipeline", LEADS).detail.actions
                if i.press.action == "move_stage")

    assert [(a.name, a.kind, a.options) for a in move.press.ask] == [
        ("stage", "choice", ["New", "Contacted", "Won"])
    ]


def test_the_add_form_asks_only_for_what_people_fill_in() -> None:
    form = recipes_for("pipeline", LEADS).layout.elements["form"]

    assert form.props.fields == LEADS.person_fields()
    assert form.on["submit"].action == "add"
