"""interface.v2 validator — the seven §6 rules, each repairing by DROPPING the
offending block or button with a note, never failing the page."""

from __future__ import annotations

from repkate_backend.modules.workflow_app_service.spec.grammar.blocks import Interface
from repkate_backend.modules.workflow_app_service.spec.grammar.facts import SectionFacts
from repkate_backend.modules.workflow_app_service.spec.validate import validate_interface

FACTS = SectionFacts(
    section="Leads",
    entity="Lead",
    columns=[
        {"name": "subject", "label": "Lead", "kind": "subject"},
        {"name": "contact", "label": "Contact", "kind": "phone", "set_by": "person"},
        {"name": "owner", "label": "Owner", "kind": "person", "set_by": "person"},
        {"name": "source", "label": "Source", "kind": "badge", "set_by": "person"},
        {"name": "sheet", "label": "Sheet row", "kind": "link"},
        {"name": "last_follow_up", "label": "Last follow-up", "kind": "timestamp"},
    ],
    stages=["New", "Contacted", "Won"],
    stages_set_by="person",
    parts=[{"name": "Follow-up reminder", "inputs": ["contact"]}, {"name": "Monday summary"}],
    has_store=True,
    sections=["Deals"],
)


def _interface(elements: dict, sources: dict | None = None, state: dict | None = None, detail: dict | None = None) -> Interface:
    elements = {"page": {"type": "Page", "children": list(elements)}, **elements}
    return Interface.model_validate(
        {"sources": sources or {}, "layout": {"root": "page", "elements": elements, "state": state or {}}, "detail": detail}
    )


def _codes(review) -> list[str]:
    return [n.code for n in review.notes]


def test_rule_1_source_must_exist_and_fit_the_block() -> None:
    review = validate_interface(_interface(
        {"a": {"type": "Stat", "props": {"label": "Open", "source": "missing"}},
         "b": {"type": "Stat", "props": {"label": "Open", "source": "rows"}},
         "c": {"type": "Table", "props": {"source": "rows", "columns": ["subject"]}}},
        sources={"rows": {"kind": "records"}},
    ), FACTS)
    assert review.interface.layout.elements["page"].children == ["c"]
    assert _codes(review) == ["block_dropped", "block_dropped"]
    assert "does not exist" in review.notes[0].message and "needs a aggregate source" in review.notes[1].message


def test_rule_2_fields_must_exist_with_compatible_kinds() -> None:
    review = validate_interface(_interface(
        {"t": {"type": "Table", "props": {"source": "rows", "columns": ["subject", "budget"]}},
         "tl": {"type": "Timeline", "props": {"source": "rows", "by": "owner"}},
         "ok": {"type": "Board", "props": {"source": "rows", "group": "stage", "card": ["subject"]}}},
        sources={
            "rows": {"kind": "records"},
            "bad_sum": {"kind": "aggregate", "fn": "sum", "field": "owner"},
            "bad_series": {"kind": "series", "by": "owner"},
            "bad_groups": {"kind": "groups", "by": "last_follow_up"},
        },
    ), FACTS)
    assert review.interface.layout.elements["page"].children == ["ok"]
    assert set(review.interface.sources) == {"rows"}
    assert _codes(review).count("source_dropped") == 3


def test_rule_3_row_shape_is_repaired_after_drops() -> None:
    review = validate_interface(Interface.model_validate({
        "sources": {"open": {"kind": "aggregate"}},
        "layout": {"root": "page", "elements": {
            "page": {"type": "Page", "children": ["row", "big"]},
            "row": {"type": "Row", "children": ["a", "b"]},
            "a": {"type": "Stat", "props": {"label": "Open", "source": "open"}},
            "b": {"type": "Stat", "props": {"label": "Open", "source": "gone"}},
            "big": {"type": "Row", "children": ["c", "d", "e", "f", "g"]},
            **{k: {"type": "Stat", "props": {"label": k, "source": "open"}} for k in "cdefg"},
        }},
    }), FACTS)
    page = review.interface.layout.elements["page"]
    assert page.children == ["a", "big"]  # one-child Row unwrapped
    assert review.interface.layout.elements["big"].children == ["c", "d", "e", "f"]
    assert {"row_unwrapped", "row_trimmed"} <= set(_codes(review))


def test_rule_4_actions_must_be_wired_to_something_real() -> None:
    review = validate_interface(_interface(
        {"t": {"type": "Table", "props": {"source": "rows", "columns": ["subject"], "actions": [
            {"label": "Remind", "press": {"action": "run_part", "params": {"part": "Follow-up reminder", "inputs": {"contact": {"$item": "contact"}}}}},
            {"label": "Ghost", "press": {"action": "run_part", "params": {"part": "Nope"}}},
            {"label": "Rename", "press": {"action": "edit", "params": {"field": "last_follow_up"}}},
            {"label": "Assign", "press": {"action": "edit", "params": {"field": "owner"}}},
            {"label": "Open sheet", "press": {"action": "open", "params": {"url": "sheet"}}},
            {"label": "Open contact", "press": {"action": "open", "params": {"url": "contact"}}},
            {"label": "Deals", "press": {"action": "open", "params": {"section": "Deals"}}},
            {"label": "Elsewhere", "press": {"action": "open", "params": {"section": "Nowhere"}}},
        ]}},
         "b": {"type": "Button", "props": {"label": "Summary"}, "on": {"press": {"action": "run_part", "params": {"part": "Nope"}}}}},
        sources={"rows": {"kind": "records"}},
    ), FACTS)
    table = review.interface.layout.elements["t"]
    assert [a.label for a in table.props.actions] == ["Remind", "Assign", "Open sheet", "Deals"]
    assert "b" not in review.interface.layout.elements
    assert _codes(review).count("action_dropped") == 4 and "block_dropped" in _codes(review)


def test_rule_4_store_actions_need_a_store() -> None:
    no_store = FACTS.model_copy(update={"has_store": False})
    review = validate_interface(_interface(
        {"f": {"type": "Form", "props": {"label": "Add lead", "fields": ["contact"]}, "on": {"submit": {"action": "add"}}},
         "bd": {"type": "Board", "props": {"source": "rows", "card": ["subject"]},
                "on": {"move": {"action": "move_stage"}, "open": {"action": "open", "params": {"record": {"$item": "key"}}}}}},
        sources={"rows": {"kind": "records"}},
    ), no_store)
    board = review.interface.layout.elements["bd"]
    assert "f" not in review.interface.layout.elements
    assert set(board.on) == {"open"}
    assert all("needs a store" in n.message for n in review.notes)


def test_rule_5_state_paths_must_be_declared() -> None:
    elements = {
        "page": {"type": "Page", "children": ["tabs", "v", "w"]},
        "tabs": {"type": "Tabs", "children": ["x", "y"], "props": {"state": "/tab", "tabs": [{"label": "Open", "value": "open"}, {"label": "Done", "value": "done"}]}},
        "x": {"type": "Table", "props": {"source": "rows", "columns": ["subject"]}},
        "y": {"type": "Table", "props": {"source": "rows", "columns": ["subject"]}},
        "v": {"type": "Button", "props": {"label": "Mine"}, "on": {"press": {"action": "view", "params": {"state": "/filters/owner", "value": "me"}}}},
        "w": {"type": "Button", "props": {"label": "All"}, "on": {"press": {"action": "view", "params": {"state": "/tab", "value": "open"}}}},
    }
    sources = {"rows": {"kind": "records"}, "mine": {"kind": "records", "where": [{"kind": "eq", "field": "owner", "value": {"$state": "/filters/owner"}}]}}
    review = validate_interface(Interface.model_validate(
        {"sources": sources, "layout": {"root": "page", "elements": elements, "state": {"/tab": "open"}}}
    ), FACTS)
    assert review.interface.layout.elements["page"].children == ["tabs", "w"]
    assert "mine" not in review.interface.sources
    assert all("undeclared state" in n.message or "not declared" in n.message for n in review.notes)


def test_rule_6_machine_words_drop_the_block_or_the_button() -> None:
    review = validate_interface(_interface(
        {"s": {"type": "Stat", "props": {"label": "Runs today", "source": "n"}},
         "t": {"type": "Table", "props": {"source": "rows", "columns": ["subject"], "actions": [
             {"label": "Trigger workflow", "press": {"action": "export"}},
             {"label": "Export", "press": {"action": "export"}}]}}},
        sources={"n": {"kind": "aggregate"}, "rows": {"kind": "records"}},
    ), FACTS)
    assert review.interface.layout.elements["page"].children == ["t"]
    assert [a.label for a in review.interface.layout.elements["t"].props.actions] == ["Export"]
    assert all("says" in n.message for n in review.notes)


def test_rule_7_the_page_always_renders() -> None:
    review = validate_interface(_interface(
        {"s": {"type": "Stat", "props": {"label": "Open", "source": "gone"}}},
    ), FACTS)
    page = review.interface.layout.elements["page"]
    assert page.children == ["empty_state"]
    assert review.interface.layout.elements["empty_state"].props.text == "No leads yet."


def test_detail_is_pruned_not_failed() -> None:
    review = validate_interface(_interface(
        {"t": {"type": "Table", "props": {"source": "rows", "columns": ["subject"]}}},
        sources={"rows": {"kind": "records"}},
        detail={"fields": ["contact", "budget"], "attachments": True, "subtables": ["owner"],
                "actions": [{"label": "Approve", "press": {"action": "answer"}},
                            {"label": "Nope", "press": {"action": "run_part", "params": {"part": "Nope"}}}]},
    ), FACTS)
    detail = review.interface.detail
    assert detail is not None
    assert detail.fields == ["contact"] and detail.subtables == [] and detail.attachments is False
    assert [a.label for a in detail.actions] == ["Approve"]


def test_overview_sources_must_name_a_section() -> None:
    review = validate_interface(_interface(
        {"a": {"type": "Stat", "props": {"label": "Leads", "source": "n"}},
         "b": {"type": "Stat", "props": {"label": "Leads", "source": "own"}}},
        sources={"n": {"kind": "aggregate", "section": "Leads"}, "own": {"kind": "aggregate"}},
    ), None, sections={"Leads": FACTS})
    assert review.interface.layout.elements["page"].children == ["a"]
    assert "names no section" in review.notes[0].message
