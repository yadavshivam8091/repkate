"""A section spec from a PLAN — what the builder proposes before any part exists.

The person accepts an app they can see, so a planned section needs a real
`TrackerSection` the app surface can draw with sample rows. It carries no
transformer and is never validated against a workflow: there is no workflow
yet. When the part that feeds it is built, the design worker replaces this
with a spec derived from the real thing.
"""

from __future__ import annotations

from typing import Any

from .contracts import (
    ActionSpec,
    FieldSpec,
    FormField,
    TableView,
    TrackerSection,
    Transformer,
    UtilitySection,
)

#: Columns the grammar draws for every section — never part of the agreement.
_NATIVE_KINDS = frozenset({"subject", "state", "stage", "updated"})


#: Label words that give away a column's kind. ponytail: word match, the design
#: pass rebinds kinds against the real workflow anyway.
_KIND_WORDS = {
    "timestamp": {"date", "due", "deadline", "received", "created", "time", "when"},
    "currency": {"amount", "value", "price", "total", "cost", "fee"},
    "person": {"owner", "assigned", "assignee", "handled", "handler", "who", "rep", "technician"},
    "badge": {"priority", "channel", "source", "category", "type", "severity"},
    "phone": {"phone", "mobile", "whatsapp"},
    "email": {"email"},
}


def _kind_for(label: str) -> str:
    words = set(_slug(label).split("_"))
    return next((kind for kind, hints in _KIND_WORDS.items() if words & hints), "field")


def planned_tracker_spec(
    *,
    entity: str,
    columns: list[str],
    stages: list[str],
    intake_label: str | None,
    person_columns: list[str] | None = None,
    stages_set_by: str = "automation",
    keeps: str | None = None,
) -> dict[str, Any]:
    """`columns` are plain labels in the user's words ("Customer", "Issue");
    `stages` name the path a row moves through; `person_columns` are the labels
    people change by hand. All come from the plan."""
    # The subject column IS the entity and the state column IS the status, so a
    # model column naming either would draw the same thing twice — live, a plan
    # for complaints showed "Complaint · Customer · Complaint · … · Status · Status".
    taken = {_slug(entity), "status", "state", "stage"}
    by_hand = {_slug(label) for label in person_columns or []}
    fields: list[FieldSpec] = []
    for label in columns:
        name = _slug(label)
        if not label.strip() or name in taken:
            continue
        taken.add(name)
        fields.append(FieldSpec(
            name=name, label=label.strip(), kind=_kind_for(label),
            set_by="person" if name in by_hand else "automation",
        ))
    table = TableView(
        columns=[FieldSpec(name="subject", label=entity.strip() or "Record", kind="subject")]
        + fields
        + [FieldSpec(name="state", label="Status", kind="state")],
        empty_label="Nothing here yet.",
    )
    # The manual way in is always drawn: a planned section has no automation
    # feeding it yet, and the form is how the person sees what a row holds.
    action = ActionSpec(
        label=f"Add {entity.strip().lower() or 'record'}",
        fields=[FormField(name=f.name, label=f.label) for f in fields],
    )
    spec = TrackerSection(entity_label=entity.strip() or "Record", collection=table, action=action)
    out = spec.model_dump(by_alias=True)
    # Not part of the render grammar — read by the builder to show the path
    # and where rows will come from, so the plan stays one object.
    out["planned"] = {
        "stages": [s.strip() for s in stages if s.strip()], "intake": intake_label,
        "stages_set_by": stages_set_by,
        # Where the plan said records live; the design pass re-reads it when the
        # transformer could not pin the store's location yet.
        "keeps": (keeps or "").strip() or None,
    }
    return out


def column_name(label: str) -> str:
    """The field name a plain column label becomes — so a link declared at plan
    time names the same column the spec ends up with."""
    return _slug(label)


def _slug(label: str) -> str:
    slug = "".join(ch if ch.isalnum() else "_" for ch in label.strip().lower()).strip("_")
    return slug or "field"


def plan_columns(planned: dict[str, Any]) -> set[str]:
    """Agreed column names, minus the natives. Reads whichever view the plan
    used and tolerates a spec missing any of it."""
    view = planned.get("collection") or planned.get("history") or {}
    columns = view.get("columns") if isinstance(view, dict) else None
    return {
        str(col.get("name"))
        for col in columns or []
        if isinstance(col, dict) and col.get("name") and col.get("kind", "field") not in _NATIVE_KINDS
    }


def plan_stages(planned: dict[str, Any]) -> set[str]:
    stages = (planned.get("planned") or {}).get("stages") if isinstance(planned.get("planned"), dict) else None
    return {str(s).strip().lower() for s in stages or [] if str(s).strip()}


def deviates_from_plan(
    planned: dict[str, Any], section: TrackerSection | UtilitySection, transformer: Transformer
) -> bool:
    """True when the design no longer shows what the person agreed to: a column
    set that differs by name, or (when the plan named stages) a stage set that
    differs by label."""
    view = section.history if isinstance(section, UtilitySection) else section.collection
    designed_columns = {
        col.name for col in getattr(view, "columns", None) or getattr(view, "card_fields", None) or []
        if col.kind not in _NATIVE_KINDS
    }
    if plan_columns(planned) != designed_columns:
        return True
    agreed_stages = plan_stages(planned)
    designed_stages = {rule.label.strip().lower() for rule in transformer.out.stages}
    return bool(agreed_stages) and agreed_stages != designed_stages
