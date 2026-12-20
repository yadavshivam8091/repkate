"""Validate an authored section against the facts it was allowed to use.

The output type already makes most bad specs unrepresentable — an unknown
component, a layout, a size. What it cannot check is *reference validity* and
*vocabulary*: whether a path exists, whether the subject is a legal candidate,
whether the model slipped machine words into a label. That is this module.

A failure is not an exception: it returns problems so the caller can either
retry authoring or fall back to the deterministic spec. Publish never blocks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .contracts import (
    FIELD_KIND_TYPES,
    FeedView,
    FieldSpec,
    TableView,
    TrackerSection,
    Transformer,
    UtilitySection,
)

#: Words that reveal the machine. A user-facing label containing one of these
#: means the model leaked plumbing — the single defect this product exists to
#: avoid, so it is a hard failure rather than a warning.
BANNED_WORDS = frozenset(
    {
        "workflow",
        "run",
        "runs",
        "step",
        "steps",
        "trigger",
        "execution",
        "executed",
        "queued",
        "job",
        "pipeline",
    }
)

_WORD = re.compile(r"[a-z]+")

MAX_COLUMNS = 5
MAX_TILES = 3
MAX_FIELDS = 5


@dataclass(frozen=True)
class Problem:
    code: str
    message: str


def leaks_machine_words(text: str) -> str | None:
    """The banned word this text contains, or None. Public because a suggested
    section NAME gets the same check an authored label does — one definition of
    "leaks plumbing", not two that can drift apart."""
    for word in _WORD.findall(text.lower()):
        if str(word) in BANNED_WORDS:
            return str(word)
    return None


def _columns_of(section: TrackerSection | UtilitySection) -> list[FieldSpec]:
    """The columns a user actually reads, whichever variant is in play.

    A feed has none by design — its roles name fields directly and the layout
    is fixed — so it returns empty here and is exempt from the column checks.
    """
    if isinstance(section, UtilitySection):
        return section.history.columns
    collection = section.collection
    if isinstance(collection, TableView):
        return collection.columns
    if isinstance(collection, FeedView):
        return []
    return collection.card_fields


def _typed_field_problems(
    where: str,
    *,
    name: str,
    kind: str,
    transformer: Transformer,
    path_types: dict[str, str],
) -> list[Problem]:
    """A semantic kind is a promise about the value — check it against the
    bound path's DECLARED type, so "currency" on a string is refused at design
    time instead of rendering "₹NaN" at read time."""
    allowed = FIELD_KIND_TYPES.get(kind)
    if allowed is None:  # subject/stage/updated/state/field — untyped natives
        return []
    path = transformer.out.fields.get(name)
    if path is None:
        return [
            Problem(
                "kind_unbound",
                f"{where} {name!r} is tagged {kind!r} but the transformer keeps no "
                f"field of that name, so there is nothing to type-check",
            )
        ]
    declared = path_types.get(path)
    if declared is None:
        return []  # the binding itself is already reported as unknown_path
    if declared not in allowed:
        return [
            Problem(
                "kind_type_mismatch",
                f"{where} {name!r} is tagged {kind!r}, which needs "
                f"{sorted(allowed)}, but {path!r} is declared {declared!r}",
            )
        ]
    return []


def validate_section(
    section: TrackerSection | UtilitySection,
    transformer: Transformer,
    *,
    facts: dict[str, Any],
) -> list[Problem]:
    """Every way an authored section can be wrong despite type-checking.

    `facts` is the adapter's payload — the same structure the model was given,
    so the legal sets here are exactly what it was shown."""
    problems: list[Problem] = []
    #: path → declared JSON type; the same structure the model was shown.
    path_types: dict[str, str] = dict(facts.get("bindable_paths") or {})
    legal_paths = set(path_types)
    legal_steps = set(facts.get("steps_that_could_be_stages") or []) | set(
        facts.get("steps_producing_files") or []
    )
    candidates = set(facts.get("subject_candidates") or [])

    # ── Subject: the one field that corrupts data when wrong ──
    if transformer.out.subject not in candidates:
        problems.append(
            Problem(
                "subject_not_a_candidate",
                f"subject {transformer.out.subject!r} is not one of the listed candidates "
                f"{sorted(candidates)} — a key that can be null splits or orphans rows",
            )
        )

    # ── References must resolve ──
    for rule in transformer.out.stages:
        if rule.step not in legal_steps:
            problems.append(
                Problem(
                    "unknown_step",
                    f"stage references step {rule.step!r}, which does not exist",
                )
            )
    for label, path in transformer.out.fields.items():
        if path not in legal_paths:
            problems.append(
                Problem("unknown_path", f"field {label!r} binds {path!r}, which is not bindable")
            )
    if transformer.out.title and transformer.out.title not in legal_paths:
        problems.append(
            Problem("unknown_path", f"title binds {transformer.out.title!r}, not bindable")
        )

    # ── Semantic kinds: each tag is a promise, checked against the binding ──
    columns = _columns_of(section)
    for column in columns:
        problems += _typed_field_problems(
            "column",
            name=column.name,
            kind=column.kind,
            transformer=transformer,
            path_types=path_types,
        )

    # ── Feed roles: names must bind, and bind to words ──
    feed = (
        section.collection
        if isinstance(section, TrackerSection) and isinstance(section.collection, FeedView)
        else None
    )
    if feed is not None:
        roles = [("body", feed.body), ("who", feed.who), ("when", feed.when), ("tag", feed.tag)]
        for role, name in roles:
            if name is None:
                continue
            problems += _typed_field_problems(
                f"feed {role}",
                name=name,
                # Every feed role is words: body/who/tag read as text, when as
                # a timestamp. All of them demand a string binding.
                kind="timestamp" if role == "when" else "text",
                transformer=transformer,
                path_types=path_types,
            )

    # ── Summary: the digest slot must name a real, textual field ──
    if isinstance(section, TrackerSection) and section.summary is not None:
        problems += _typed_field_problems(
            "summary",
            name=section.summary.field,
            kind="text",
            transformer=transformer,
            path_types=path_types,
        )

    # ── Vocabulary: no machine words anywhere a user reads ──
    labels: list[tuple[str, str]] = [("entity_label", section.entity_label)]
    labels += [("stage", rule.label) for rule in transformer.out.stages]
    if isinstance(section, TrackerSection):
        labels += [("column", column.label) for column in columns]
        labels += [("tile", tile.label) for tile in section.tiles]
        labels.append(("empty", section.collection.empty_label))
        if section.summary is not None:
            labels.append(("summary", section.summary.label))
        if section.action:
            labels.append(("action", section.action.label))
        for action in section.collection.actions:
            labels.append(("row_action", action.label))
    else:
        labels += [("column", column.label) for column in columns]
        labels.append(("empty", section.history.empty_label))
        labels.append(("action", section.form.label))
    for where, text in labels:
        leaked = leaks_machine_words(text)
        if leaked:
            problems.append(
                Problem(
                    "machine_vocabulary",
                    f"{where} label {text!r} says {leaked!r} — users never see plumbing words",
                )
            )

    # ── Budgets: a row is a summary, not a payload dump ──
    if len(columns) > MAX_COLUMNS:
        problems.append(Problem("too_many_columns", f"{len(columns)} columns; keep {MAX_COLUMNS}"))
    # A feed carries no columns by design — its roles are the whole row.
    if not columns and feed is None:
        problems.append(Problem("no_columns", "a section with no columns shows nothing"))
    if isinstance(section, TrackerSection) and len(section.tiles) > MAX_TILES:
        problems.append(Problem("too_many_tiles", f"{len(section.tiles)} tiles; keep {MAX_TILES}"))
    if len(transformer.out.fields) > MAX_FIELDS:
        problems.append(
            Problem(
                "too_many_fields",
                f"{len(transformer.out.fields)} row fields; keep {MAX_FIELDS}",
            )
        )

    # ── The form must ask for inputs the workflow actually declares ──
    #
    # The agent builds the form FROM those inputs, so this can only fail on a
    # hand-authored frozen spec — which is exactly the one nobody re-checks.
    # A field that is not an input is silently dropped at command time, so the
    # run starts without it and fails somewhere far away from the typo.
    declared = {
        str(item["name"]) for item in facts.get("all_inputs") or [] if item.get("name")
    }
    form = section.form if isinstance(section, UtilitySection) else section.action
    for field in form.fields if form else []:
        if field.name not in declared:
            problems.append(
                Problem(
                    "unknown_input",
                    f"the form asks for {field.name!r}, which this workflow does not accept",
                )
            )

    # ── Links: a relation must point at a real section, through a real column ──
    for relation in section.relations:
        if relation.field not in {c.name for c in columns}:
            problems.append(
                Problem(
                    "relation_unbound",
                    f"the link to {relation.section!r} says it is held in {relation.field!r}, "
                    f"which this section has no column for",
                )
            )

    # ── The subject must actually be shown ──
    #
    # Except in a feed, where a row is identified by who said it and when —
    # forcing a subject column onto messages would be the table sneaking back.
    if feed is None and not any(column.kind == "subject" for column in columns):
        problems.append(
            Problem("subject_not_shown", "no column shows the subject, so rows are unidentifiable")
        )

    return problems


def problems_as_feedback(problems: list[Problem]) -> str:
    """Machine-readable enough for a repair attempt, readable enough for a log."""
    return "; ".join(f"[{problem.code}] {problem.message}" for problem in problems)


# ── interface.v2 — the composed layout (INTERFACE_SPEC_V2 §6) ───────────────
#
# Repairable, never fatal: a block or button that fails a rule is DROPPED with
# a note and the page still renders. Rules 1–7 read what each block declares
# about itself (NEEDS_SOURCE, FIELD_PROPS, ROW_SHAREABLE, REQUIRED_EVENTS), so
# a new block never touches this code.

from repkate_backend.common.labels import humanise  # noqa: E402

from .contracts import BoardView  # noqa: E402
from .grammar.actions import STORE_ACTIONS, ActionItem  # noqa: E402
from .grammar.blocks import CONTAINERS as CONTAINER_TYPES  # noqa: E402
from .grammar.blocks import Interface, Page, Text, _Container  # noqa: E402
from .grammar.expressions import state_paths  # noqa: E402
from .grammar.facts import FactColumn, FactPart, SectionFacts  # noqa: E402
from .grammar.predicates import TIME_PREDICATES  # noqa: E402
from .grammar.sources import LINK_KINDS, TIMESTAMP_KINDS, Latest, Related  # noqa: E402


@dataclass(frozen=True)
class InterfaceReview:
    interface: Interface
    notes: list[Problem]


def section_facts(
    section: TrackerSection | UtilitySection,
    transformer: Transformer,
    *,
    name: str,
    parts: list[FactPart] | None = None,
    sections: list[str] | None = None,
    related: list[str] | None = None,
) -> SectionFacts:
    """The facts a section's interface may reference, from its spec."""
    view = section.history if isinstance(section, UtilitySection) else section.collection
    if isinstance(view, FeedView):
        roles = [("body", view.body, "text"), ("who", view.who, "person"),
                 ("when", view.when, "timestamp"), ("tag", view.tag, "badge")]
        columns = [FactColumn(name=n, label=humanise(n), kind=k) for _, n, k in roles if n]
    else:
        specs = view.columns if isinstance(view, TableView) else view.card_fields
        columns = [FactColumn(name=c.name, label=c.label, kind=c.kind, set_by=c.set_by) for c in specs]
    stages = [rule.label for rule in transformer.out.stages]
    if not stages and isinstance(view, BoardView):
        stages = list(view.lanes)
    has_store = transformer.store is not None
    if transformer.out.stages:
        stages_set_by = "person" if all(r.set_by == "person" for r in transformer.out.stages) else "automation"
    else:
        stages_set_by = "person" if has_store else "automation"
    return SectionFacts(
        section=name,
        entity=section.entity_label,
        columns=columns,
        stages=stages,
        stages_set_by=stages_set_by,
        parts=parts or [],
        has_store=has_store,
        has_attachments=bool(transformer.out.outputs),
        sections=sections or [],
        relations=list(section.relations),
        related=related or [],
    )


def _leak(*texts: str | None) -> str | None:
    for text in texts:
        if text and (word := leaks_machine_words(text)):
            return f"label {text!r} says {word!r}"
    return None


def _binding_problem(binding: Any, sf: SectionFacts, declared: set[str]) -> str | None:
    """Rule 4 (wired to something real), 5 (state declared), 6 (labels)."""
    if leak := _leak(binding.confirm.title if binding.confirm else None, *(a.label for a in binding.ask)):
        return leak
    if missing := state_paths(binding.model_dump(by_alias=True)) - declared:
        return f"uses undeclared state {sorted(missing)}"
    p = binding.params
    if binding.action in STORE_ACTIONS and not sf.has_store:
        return f"{binding.action} needs a store and {sf.section!r} keeps none"
    if binding.action == "run_part":
        part = sf.part(p.part)
        if part is None:
            return f"part {p.part!r} does not exist"
        if unknown := set(p.inputs) - set(part.inputs):
            return f"part {p.part!r} takes no input {sorted(unknown)}"
    elif binding.action == "edit" and sf.set_by(p.field) != "person":
        return f"field {p.field!r} is not set by people"
    elif binding.action == "move_stage" and not (sf.stages and sf.stages_set_by == "person"):
        return "stages are not set by people"
    elif binding.action == "add":
        if bad := [f for f in p.values if sf.set_by(f) != "person"]:
            return f"add sets fields not set by people {bad}"
    elif binding.action == "open":
        if p.section is not None and p.section not in sf.sections and p.section != sf.section:
            return f"section {p.section!r} does not exist"
        if p.url is not None and sf.kind_of(p.url) not in LINK_KINDS:
            return f"{p.url!r} is not a link field"
    elif binding.action == "export" and p.section not in (None, sf.section, *sf.sections):
        return f"section {p.section!r} does not exist"
    elif binding.action == "view" and p.state not in declared:
        return f"state {p.state!r} is not declared"
    return None


def _field_problems(owner: Any, sf: SectionFacts) -> str | None:
    """Rule 2 from FIELD_PROPS: every named field exists with a compatible kind."""
    props = getattr(owner, "props", owner)
    for prop, kinds in type(owner).FIELD_PROPS.items():
        value = getattr(props, prop, None)
        for field in value if isinstance(value, list) else ([value] if value else []):
            kind = sf.kind_of(field)
            if kind is None:
                return f"field {field!r} does not exist on {sf.section!r}"
            if kinds is not None and kind not in kinds:
                return f"field {field!r} is {kind!r}, needs one of {sorted(kinds)}"
    return None


def _source_problem(
    src: Any, sf: SectionFacts | None, declared: set[str], owner: SectionFacts | None = None
) -> str | None:
    if sf is None:
        return f"names section {src.section!r}, which does not exist" if src.section else "names no section"
    if missing := state_paths(src.model_dump(by_alias=True)) - declared:
        return f"uses undeclared state {sorted(missing)}"
    if isinstance(src, Related):
        if owner is None:
            return "belongs to no section"
        if sf.section == owner.section:
            return "links a part to itself"
        if sf.relation_to(owner.section) is None:
            return f"section {sf.section!r} keeps no link back to {owner.section!r}"
    if isinstance(src, Latest):
        return None if sf.part(src.of) else f"part {src.of!r} does not exist"
    if problem := _field_problems(src, sf):
        return problem
    for pred in src.where:
        kind = sf.kind_of(pred.field)
        if kind is None:
            return f"filters on {pred.field!r}, which does not exist"
        if pred.kind in TIME_PREDICATES and kind not in TIMESTAMP_KINDS:
            return f"{pred.kind} needs a timestamp, {pred.field!r} is {kind!r}"
    sort = getattr(src, "sort", None)
    if sort and sf.kind_of(sort.field) is None:
        return f"sorts on {sort.field!r}, which does not exist"
    return None


def _prune_actions(items: list[ActionItem], sf: SectionFacts, declared: set[str],
                   notes: list[Problem], where: str) -> list[ActionItem]:
    kept = []
    for item in items:
        problem = _leak(item.label) or _binding_problem(item.press, sf, declared)
        if problem:
            notes.append(Problem("action_dropped", f"{where} action {item.label!r}: {problem}"))
        else:
            kept.append(item)
    return kept


def validate_interface(
    interface: Interface,
    facts: SectionFacts | None,
    *,
    sections: dict[str, SectionFacts] | None = None,
) -> InterfaceReview:
    """Rules 1–7. `facts` is the owning section (None for the app overview,
    where every source must name a section in `sections`)."""
    notes: list[Problem] = []
    work = interface.model_copy(deep=True)
    layout = work.layout
    declared = set(layout.state)
    by_name = dict(sections or {})
    if facts is not None:
        by_name.setdefault(facts.section, facts)

    def facts_for(section: str | None) -> SectionFacts | None:
        return facts if section is None else by_name.get(section)

    # Rule 1 half: a source must resolve before any block can lean on it.
    for sid, src in list(work.sources.items()):
        if problem := _source_problem(src, facts_for(src.section), declared, facts):
            notes.append(Problem("source_dropped", f"source {sid!r}: {problem}"))
            del work.sources[sid]

    def block_problem(eid: str, el: Any) -> str | None:
        props = getattr(el, "props", None)
        if leak := _leak(getattr(props, "label", None), getattr(props, "text", None),
                         *(t.label for t in getattr(props, "tabs", []))):
            return leak
        sf = facts
        if (sid := el.source_id) is not None:
            src = work.sources.get(sid)
            if src is None:
                return f"source {sid!r} does not exist"
            if src.kind != el.NEEDS_SOURCE:
                return f"{el.type} needs a {el.NEEDS_SOURCE} source, {sid!r} is {src.kind}"
            sf = facts_for(src.section)
        if el.type == "Tabs" and props.state not in declared:
            return f"state {props.state!r} is not declared"
        if el.type in CONTAINER_TYPES:
            return None
        if sf is None:
            return "belongs to no section"
        if el.type == "Stages" and not sf.stages:
            return f"{sf.section!r} has no stages"
        if problem := _field_problems(el, sf):
            return problem
        if missing := state_paths(getattr(props, "model_dump", dict)(by_alias=True)) - declared:
            return f"uses undeclared state {sorted(missing)}"
        for event, binding in list(el.on.items()):
            if problem := _binding_problem(binding, sf, declared):
                if event in el.REQUIRED_EVENTS:
                    return f"{event}: {problem}"
                notes.append(Problem("action_dropped", f"{eid!r} on.{event}: {problem}"))
                del el.on[event]
        if el.type == "Form":
            submit = el.on["submit"]
            if submit.action == "add":
                bad = [f for f in props.fields if sf.set_by(f) != "person"]
                if bad:
                    return f"form fields not set by people {bad}"
            elif submit.action == "run_part":
                part = sf.part(submit.params.part)
                bad = [f for f in props.fields if part and f not in part.inputs]
                if bad:
                    return f"part {submit.params.part!r} takes no input {bad}"
            else:
                return f"a form submits add or run_part, not {submit.action}"
        if hasattr(props, "actions"):
            props.actions = _prune_actions(props.actions, sf, declared, notes, repr(eid))
        return None

    def prune(eid: str) -> str | None:
        """Keep, drop (None) or hoist (a different id) this element."""
        el = layout.elements[eid]
        if problem := block_problem(eid, el):
            notes.append(Problem("block_dropped", f"{el.type} {eid!r}: {problem}"))
            return None
        if not isinstance(el, _Container):
            return eid
        kept_idx = [(i, k) for i, c in enumerate(el.children) if (k := prune(c))]
        kept = [k for _, k in kept_idx]
        if el.type == "Tabs":
            el.props.tabs = [el.props.tabs[i] for i, _ in kept_idx]
            if len(kept) < 2:
                notes.append(Problem("block_dropped", f"Tabs {eid!r}: fewer than two tabs left"))
                return kept[0] if kept else None
        if el.type == "Row":
            if len(kept) > 4:
                notes.append(Problem("row_trimmed", f"Row {eid!r}: keeps 4 of {len(kept)} children"))
                kept = kept[:4]
            if len(kept) == 1:
                notes.append(Problem("row_unwrapped", f"Row {eid!r}: one child left, shown on its own"))
                return kept[0]
        if not kept and eid != layout.root:
            notes.append(Problem("block_dropped", f"{el.type} {eid!r}: nothing left inside"))
            return None
        el.children = kept
        return eid

    root = prune(layout.root)
    if root is None or not layout.elements[root].__dict__.get("children", True):
        # Rule 7: the page always renders — with the record word, not a blank.
        entity = (facts.entity if facts else "record").lower()
        layout.elements["empty_state"] = Text.model_validate(
            {"type": "Text", "props": {"text": f"No {entity}s yet."}}
        )
        layout.elements[layout.root] = Page.model_validate({"type": "Page", "children": ["empty_state"]})
        root = layout.root
    layout.root = root
    reachable: set[str] = set()
    stack = [root]
    while stack:
        eid = stack.pop()
        reachable.add(eid)
        stack += getattr(layout.elements[eid], "children", [])
    layout.elements = {k: v for k, v in layout.elements.items() if k in reachable}

    if work.detail is not None and facts is not None:
        d = work.detail
        for f in [f for f in d.fields if facts.kind_of(f) is None]:
            notes.append(Problem("detail_field_dropped", f"detail field {f!r} does not exist"))
            d.fields.remove(f)
        for f in [f for f in d.subtables if facts.kind_of(f) != "table"]:
            notes.append(Problem("detail_field_dropped", f"detail subtable {f!r} is not a table field"))
            d.subtables.remove(f)
        # A related list names another SECTION of this app, and that section
        # must say which of its own columns holds this one's key — a link to
        # somewhere that does not exist is dropped, never rendered empty.
        for name in list(d.related):
            other = by_name.get(name)
            if name == facts.section:
                problem = "links a part to itself"
            elif name not in facts.sections and other is None:
                problem = "is not a part of this app"
            elif other is not None and other.relation_to(facts.section) is None:
                problem = f"keeps no link back to {facts.section!r}"
            else:
                continue
            notes.append(Problem("detail_related_dropped", f"detail related {name!r} {problem}"))
            d.related.remove(name)
        if d.attachments and not facts.has_attachments:
            notes.append(Problem("detail_trimmed", "detail attachments: nothing produces files"))
            d.attachments = False
        d.actions = _prune_actions(d.actions, facts, declared, notes, "detail")
    return InterfaceReview(interface=work, notes=notes)

