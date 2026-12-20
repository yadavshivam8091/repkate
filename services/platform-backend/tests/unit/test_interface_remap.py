"""The plan→design seam: field references survive a rename, the store the plan
named survives a transformer that could not pin it, and a column a person
obviously sets is person-set even when the model forgot to say so."""

from __future__ import annotations

from repkate_backend.modules.conversation_service_v1.agents.app_author.agent import (
    _person_columns,
)
from repkate_backend.modules.workflow_app_service.spec.contracts import (
    ActionSpec,
    FieldSpec,
    TableView,
    TrackerSection,
    Transformer,
    TransformOut,
)
from repkate_backend.modules.workflow_app_service.spec.grammar.blocks import Interface
from repkate_backend.modules.workflow_app_service.spec.grammar.facts import SectionFacts
from repkate_backend.modules.workflow_app_service.spec.grammar.recipes import recipes_for
from repkate_backend.modules.workflow_app_service.spec.planned import planned_tracker_spec
from repkate_backend.modules.workflow_app_service.spec.remap import field_map, remap_fields
from repkate_backend.modules.workflow_app_service.spec.worker import replan_interface

PLANNED_COLUMNS = [
    {"name": "handler", "label": "Handler"},
    {"name": "received", "label": "Received"},
    {"name": "amount", "label": "Amount"},
    {"name": "lines", "label": "Line items"},
    {"name": "link", "label": "Sheet link"},
    {"name": "gone", "label": "Gone"},
]
DESIGNED_COLUMNS = [
    {"name": "assigned_to", "label": "handler"},
    {"name": "received_at", "label": "  Received "},
    {"name": "total", "label": "Amount"},
    {"name": "items", "label": "Line Items"},
    {"name": "row_url", "label": "Sheet Link"},
]

INTERFACE = {
    "sources": {
        "rows": {"kind": "records", "sort": {"field": "received"},
                 "where": [{"kind": "older_than", "field": "received", "than": "1d"}]},
        "by_handler": {"kind": "groups", "by": "handler"},
        "total": {"kind": "aggregate", "fn": "sum", "field": "amount"},
        "weekly": {"kind": "series", "by": "received", "split_by": "handler"},
    },
    "layout": {
        "root": "page",
        "elements": {
            "page": {"type": "Page", "children": ["table", "board", "cards", "line", "form"]},
            "table": {"type": "Table", "props": {
                "source": "rows", "columns": ["handler", "amount"],
                "actions": [
                    {"label": "Assign", "press": {"action": "edit", "params": {"field": "handler"}}},
                    {"label": "Open row", "press": {"action": "open", "params": {"url": "link"}}},
                ]}},
            "board": {"type": "Board", "props": {"source": "rows", "group": "handler", "card": ["amount"]},
                      "on": {"open": {"action": "open", "params": {"record": {"$item": "handler"}}}}},
            "cards": {"type": "Cards", "props": {"source": "rows", "fields": ["handler", "amount"]}},
            "line": {"type": "Timeline", "props": {"source": "rows", "by": "received", "fields": ["handler"]}},
            "form": {"type": "Form", "props": {"label": "Add one", "fields": ["handler", "amount"]},
                     "on": {"submit": {"action": "add", "params": {"values": {"handler": "me"}}}}},
        },
    },
    "detail": {"fields": ["handler", "gone"], "subtables": ["lines"]},
}


def test_field_map_pairs_by_label_case_and_space_insensitively() -> None:
    assert field_map(PLANNED_COLUMNS, DESIGNED_COLUMNS) == {
        "handler": "assigned_to", "received": "received_at",
        "amount": "total", "lines": "items", "link": "row_url",
    }


def test_remap_renames_every_reference_site() -> None:
    out = remap_fields(Interface.model_validate(INTERFACE), PLANNED_COLUMNS, DESIGNED_COLUMNS)
    dumped = out.model_dump(mode="json", by_alias=True)
    src, el = dumped["sources"], dumped["layout"]["elements"]

    assert src["rows"]["where"][0]["field"] == "received_at"
    assert src["rows"]["sort"]["field"] == "received_at"
    assert src["by_handler"]["by"] == "assigned_to"
    assert src["total"]["field"] == "total"
    assert src["weekly"]["by"] == "received_at"
    assert src["weekly"]["split_by"] == "assigned_to"
    assert el["table"]["props"]["columns"] == ["assigned_to", "total"]
    assert el["table"]["props"]["actions"][0]["press"]["params"]["field"] == "assigned_to"
    assert el["table"]["props"]["actions"][1]["press"]["params"]["url"] == "row_url"
    assert el["board"]["props"]["group"] == "assigned_to"
    assert el["board"]["props"]["card"] == ["total"]
    assert el["board"]["on"]["open"]["params"]["record"] == {"$item": "assigned_to"}
    assert el["cards"]["props"]["fields"] == ["assigned_to", "total"]
    assert el["line"]["props"]["by"] == "received_at"
    assert el["line"]["props"]["fields"] == ["assigned_to"]
    assert el["form"]["props"]["fields"] == ["assigned_to", "total"]
    assert el["form"]["on"]["submit"]["params"]["values"] == {"assigned_to": "me"}
    assert dumped["detail"]["fields"] == ["assigned_to", "gone"]  # unmatched label stays
    assert dumped["detail"]["subtables"] == ["items"]


def test_remap_is_a_noop_without_a_match() -> None:
    interface = Interface.model_validate(INTERFACE)
    assert remap_fields(interface, PLANNED_COLUMNS, []) is interface


# ── the replan seam ─────────────────────────────────────────────────────────

FACTS = SectionFacts(
    section="Complaints", entity="Complaint",
    columns=[
        {"name": "subject", "label": "Complaint", "kind": "subject"},
        {"name": "handler", "label": "Handler", "kind": "person", "set_by": "person"},
        {"name": "received", "label": "Received", "kind": "timestamp"},
    ],
    parts=[{"name": "Complaints"}], has_store=True,
)


def _planned_spec() -> dict:
    spec = planned_tracker_spec(
        entity="Complaint", columns=["Handler", "Received"], stages=["New", "Done"],
        intake_label="your inbox", person_columns=["Handler"], keeps="Google Sheets",
    )
    spec.update(recipes_for("desk", FACTS).model_dump(mode="json", by_alias=True, exclude_none=True))
    spec["planned"]["parts"] = ["Complaints"]
    return spec


def _designed(labels: dict[str, str], *, kind: str = "field") -> TrackerSection:
    return TrackerSection(
        entity_label="Complaint",
        collection=TableView(columns=[
            FieldSpec(name="subject", label="Complaint", kind="subject"),
            *[FieldSpec(name=n, label=label, kind=kind) for n, label in labels.items()],
            FieldSpec(name="state", label="Status", kind="state"),
        ]),
        action=ActionSpec(label="Add complaint"),
    )


def test_replan_keeps_the_store_the_plan_named_when_the_transformer_has_none() -> None:
    spec = _planned_spec()
    section = _designed({"handler": "Handler", "received": "Received"})
    transformer = Transformer(out=TransformOut(subject="{{$.trigger.from}}"))
    assert transformer.store is None

    review = replan_interface(spec, section, transformer, name="Complaints", facts={})
    assert review is not None
    assert not [n for n in review.notes if "keeps none" in n.message]

    spec["planned"]["keeps"] = None
    storeless = replan_interface(spec, section, transformer, name="Complaints", facts={})
    assert storeless is not None
    assert [n for n in storeless.notes if "keeps none" in n.message]


def test_replan_remaps_plan_names_onto_designed_names() -> None:
    spec = _planned_spec()
    section = _designed({"handled_by": "Handler", "received_at": "Received"})
    transformer = Transformer(out=TransformOut(subject="{{$.trigger.from}}"))

    review = replan_interface(spec, section, transformer, name="Complaints", facts={})
    assert review is not None
    assert not [n for n in review.notes if "does not exist" in n.message]


# ── plan-time person columns ────────────────────────────────────────────────


def test_person_columns_inferred_for_a_storage_section() -> None:
    columns = ["Customer", "Status", "Handler", "Notes", "Received"]
    assert _person_columns(columns, [], has_store=True) == ["Status", "Handler", "Notes"]
    assert _person_columns(columns, ["Customer"], has_store=True)[0] == "Customer"


def test_person_columns_inferred_for_nothing_without_a_store() -> None:
    assert _person_columns(["Status", "Owner"], [], has_store=False) == []


def test_replan_keeps_the_kind_the_plan_tagged_when_the_design_left_it_generic() -> None:
    spec = _planned_spec()
    section = _designed({"handled_by": "Handler", "received_at": "Received"})
    transformer = Transformer(out=TransformOut(subject="{{$.trigger.from}}"))

    review = replan_interface(spec, section, transformer, name="Complaints", facts={})
    assert review is not None
    assert not [n for n in review.notes if "needs a timestamp" in n.message]
