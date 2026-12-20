"""Domain recipes — code that turns a section's facts into a Layout (§5).
Variety comes from the domain; coherence from the recipe; nothing is random.
Each recipe emits only blocks the facts can feed, so the three §2 apps come
out genuinely different."""

from __future__ import annotations

import re
from collections.abc import Callable

from .actions import ActionItem
from .blocks import Button, Interface, Layout, Queue, Row
from .facts import SectionFacts
from .sources import GROUPABLE_KINDS, NUMERIC_KINDS, TIMESTAMP_KINDS, Records

_OPEN = {"action": "open", "params": {"record": {"$item": "key"}}}
_NON_STAGE_GROUPS = GROUPABLE_KINDS - {"stage", "state"}
#: Kinds no dialog can collect: the grammar's own natives and nested tables.
_NOT_EDITABLE = frozenset({"subject", "state", "stage", "updated", "table"})
#: Column kind → the dialog field that asks for it.
_ASK_KINDS = {"person": "person", "timestamp": "date", "currency": "number", "quantity": "number"}


class _Build:
    """Accumulates sources and elements; `page()` seals them into an Interface."""

    def __init__(self, facts: SectionFacts) -> None:
        self.facts = facts
        self.sources: dict[str, dict] = {}
        self.elements: dict[str, dict] = {}
        self.flow: list[str] = []
        self.state: dict[str, object] = {}
        self.timestamp = facts.first(TIMESTAMP_KINDS)
        self.row_actions = _row_actions(facts)

    def source(self, sid: str, **spec: object) -> str:
        self.sources[sid] = spec
        return sid

    def add(self, eid: str, spec: dict, *, flow: bool = True) -> str:
        self.elements[eid] = spec
        if flow:
            self.flow.append(eid)
        return eid

    def row(self, eid: str, children: list[str]) -> None:
        """A Row for 2–4 shareables; one child sits alone; none is dropped."""
        if len(children) >= 2:
            self.add(eid, {"type": "Row", "children": children[:4]})
        elif children:
            self.flow.append(children[0])

    def stat(self, eid: str, label: str, *, tone: str = "plain", **aggregate: object) -> str:
        self.source(eid, kind="aggregate", **aggregate)
        return self.add(
            eid, {"type": "Stat", "props": {"label": label, "source": eid, "tone": tone}}, flow=False
        )

    def records(self, sid: str, **spec: object) -> str:
        return self.source(sid, kind="records", **spec)

    def table(self, eid: str, source: str, *, columns: list[str] | None = None) -> str:
        columns = columns or [c.name for c in self.facts.columns] or ["subject"]
        props: dict[str, object] = {"source": source, "columns": columns, "actions": self.row_actions}
        if self.timestamp:
            props["sort"] = {"field": self.timestamp, "dir": "desc"}
        return self.add(eid, {"type": "Table", "props": props, "on": {"open": _OPEN}}, flow=False)

    def bulk(self, table_eid: str) -> None:
        """One button over a selectable table: move many rows to a stage when
        people set the stages, else run a part once per row."""
        if not self.facts.has_store or table_eid not in self.elements:
            return
        if self.facts.stages and self.facts.stages_set_by == "person":
            label = "Move to a stage"
            press = {"action": "move_stage",
                     "params": {"records": {"$selection": True}},
                     "ask": [{"name": "stage", "label": "Stage", "kind": "choice",
                              "options": list(self.facts.stages)}]}
        else:
            part = next((p for p in self.facts.parts
                         if p.inputs and all(self.facts.kind_of(i) for i in p.inputs)), None)
            if part is None:
                return
            label = part.name
            press = {"action": "run_part",
                     "params": {"part": part.name, "records": {"$selection": True},
                                "inputs": {i: {"$item": i} for i in part.inputs}}}
        self.elements[table_eid]["props"]["select"] = True
        self.add("bulk", {"type": "Button", "props": {"label": label}, "on": {"press": press}})

    def form(self, eid: str) -> None:
        fields = self.facts.person_fields()
        if self.facts.has_store and fields:
            label = f"Add {self.facts.entity.lower()}"
            self.add(eid, {"type": "Form", "props": {"label": label, "fields": fields},
                           "on": {"submit": {"action": "add"}}})

    def buttons(self, eid: str) -> None:
        """Page buttons for parts whose inputs a row cannot supply."""
        ids = []
        for part in self.facts.parts:
            if all(self.facts.kind_of(i) for i in part.inputs) and part.inputs:
                continue  # covered by a row action
            bid = self.add(f"{eid}_{len(ids)}", {
                "type": "Button", "props": {"label": part.name},
                "on": {"press": {"action": "run_part", "params": {"part": part.name}}},
            }, flow=False)
            ids.append(bid)
        self.row(eid, ids)

    def page(self, detail: dict | None = None) -> Interface:
        self.elements["page"] = {"type": "Page", "children": self.flow or ["empty"]}
        if not self.flow:
            self.add("empty", {"type": "Text", "props": {"text": f"No {self.facts.entity.lower()} yet."}})
        layout = Layout.model_validate({"root": "page", "elements": self.elements, "state": self.state})
        return Interface.model_validate({"sources": self.sources, "layout": layout, "detail": detail})

    def detail(self, *, comments: bool = False) -> dict:
        return {
            "fields": [c.name for c in self.facts.columns],
            "history": True,
            "comments": comments,
            "attachments": self.facts.has_attachments,
            "subtables": [c.name for c in self.facts.columns if c.kind == "table"],
            "related": list(self.facts.related),
            "actions": self.row_actions,
        }


def _row_actions(facts: SectionFacts) -> list[dict]:
    """Every part a row can feed becomes a row action; then open and ask."""
    items: list[dict] = []
    for part in facts.parts:
        if part.inputs and all(facts.kind_of(i) for i in part.inputs):
            items.append({"label": part.name, "press": {
                "action": "run_part",
                "params": {"part": part.name, "inputs": {i: {"$item": i} for i in part.inputs}},
            }})
    items += _editing(facts)
    link = facts.first({"link"})
    if link:
        items.append({"label": "Open link", "press": {"action": "open", "params": {"url": link}}})
    items.append({"label": f"Ask about this {facts.entity.lower()}",
                  "press": {"action": "ask", "params": {"prompt": "Tell me about ${subject}"}}})
    return [ActionItem.model_validate(i).model_dump(by_alias=True, exclude_none=True) for i in items]


def _editing(facts: SectionFacts) -> list[dict]:
    """What a person may change by hand: one `edit` per column people own, and
    a stage move when people own the stages. Only a store can be written to."""
    if not facts.has_store:
        return []
    items = [
        {"label": f"Change {c.label.lower()}",
         "press": {"action": "edit", "params": {"field": c.name},
                   "ask": [{"name": c.name, "label": c.label,
                            "kind": _ASK_KINDS.get(c.kind, "text")}]}}
        for c in facts.columns
        if c.set_by == "person" and c.kind not in _NOT_EDITABLE
    ]
    if facts.stages and facts.stages_set_by == "person":
        items.append({"label": "Change stage", "press": {
            "action": "move_stage",
            "ask": [{"name": "stage", "label": "Stage", "kind": "choice",
                     "options": list(facts.stages)}]}})
    return items


def pipeline(facts: SectionFacts) -> Interface:
    """Stats · stages · board (or table) · trend + breakdown · form."""
    b = _Build(facts)
    stats: list[str] = []
    final = facts.stages[-1] if facts.stages else None
    if final and len(facts.stages) > 1:
        stats.append(b.stat("open", "Open", where=[{"kind": "in", "field": "stage", "values": facts.stages[:-1]}]))
        won_where: list[dict] = [{"kind": "eq", "field": "stage", "value": final}]
        if b.timestamp:
            won_where.append({"kind": "within", "field": b.timestamp, "period": "this_month"})
        stats.append(b.stat("won", f"{final} this month", tone="good", where=won_where))
    else:
        stats.append(b.stat("total", f"All {facts.entity.lower()}s"))
    if b.timestamp:
        stats.append(b.stat("stale", "No follow-up 3+ days", tone="warn",
                            where=[{"kind": "older_than", "field": b.timestamp, "than": "3d"}]))
    b.row("top", stats)
    rows = b.records("rows")
    if facts.stages:
        b.add("stages", {"type": "Stages", "props": {"source": rows}})
        card = [c.name for c in facts.columns if c.kind != "table"][:3] or ["subject"]
        on: dict[str, dict] = {"open": _OPEN}
        if facts.stages_set_by == "person" and facts.has_store:
            on["move"] = {"action": "move_stage"}
        b.add("board", {"type": "Board", "props": {"source": rows, "group": "stage", "card": card,
                                                   "actions": b.row_actions}, "on": on})
    else:
        b.flow.append(b.table("table", rows))
        b.bulk("table")
    charts: list[str] = []
    if b.timestamp:
        b.source("per_week", kind="series", by=b.timestamp, period="week")
        charts.append(b.add("trend", {"type": "Trend", "props": {"label": "New per week", "source": "per_week"}}, flow=False))
    group = facts.first(_NON_STAGE_GROUPS)
    if group:
        b.source("by_group", kind="groups", by=group)
        label = next(c.label for c in facts.columns if c.name == group)
        charts.append(b.add("breakdown", {"type": "Breakdown", "props": {"label": f"By {label.lower()}", "source": "by_group"}}, flow=False))
    b.row("charts", charts)
    b.form("form")
    b.buttons("tools")
    return b.page(b.detail(comments=True))


def desk(facts: SectionFacts) -> Interface:
    """Queue first · stats · tabs open/resolved · breakdown."""
    b = _Build(facts)
    waiting = b.records("waiting", where=[{"kind": "eq", "field": "state", "value": "attention"}])
    b.add("queue", {"type": "Queue", "props": {"source": waiting, "actions": b.row_actions}, "on": {"open": _OPEN}})
    stats = [b.stat("waiting_count", "Waiting on you", tone="warn",
                    where=[{"kind": "eq", "field": "state", "value": "attention"}])]
    if b.timestamp:
        stats.append(b.stat("breached", "Older than 24h", tone="warn",
                            where=[{"kind": "older_than", "field": b.timestamp, "than": "24h"}]))
    b.row("top", stats)
    if facts.stages and len(facts.stages) > 1:
        open_where = [{"kind": "in", "field": "stage", "values": facts.stages[:-1]}]
        done_where = [{"kind": "eq", "field": "stage", "value": facts.stages[-1]}]
    else:
        open_where = [{"kind": "in", "field": "state", "values": ["pending", "attention"]}]
        done_where = [{"kind": "eq", "field": "state", "value": "ok"}]
    b.state["/tab"] = "open"
    b.records("open_rows", where=open_where)
    b.records("done_rows", where=done_where)
    b.add("tabs", {"type": "Tabs", "children": [b.table("open_table", "open_rows"), b.table("done_table", "done_rows")],
                   "props": {"state": "/tab", "tabs": [{"label": "Open", "value": "open"},
                                                       {"label": "Resolved", "value": "resolved"}]}})
    b.bulk("open_table")
    group = facts.first(_NON_STAGE_GROUPS)
    if group:
        b.source("by_group", kind="groups", by=group)
        label = next(c.label for c in facts.columns if c.name == group)
        b.add("breakdown", {"type": "Breakdown", "props": {"label": f"By {label.lower()}", "source": "by_group"}})
    b.form("form")
    b.buttons("tools")
    return b.page(b.detail(comments=True))


def ledger(facts: SectionFacts) -> Interface:
    """Stats incl. a sum · table with the currency column · trend."""
    b = _Build(facts)
    money = facts.first(NUMERIC_KINDS)
    open_where: list[dict] = (
        [{"kind": "in", "field": "stage", "values": facts.stages[:-1]}] if len(facts.stages) > 1
        else [{"kind": "in", "field": "state", "values": ["pending", "attention"]}]
    )
    stats = [b.stat("open", "Open", where=open_where)]
    if money:
        stats.append(b.stat("open_value", "Open value", fn="sum", field=money, where=open_where))
    if b.timestamp:
        stats.append(b.stat("late", "Late", tone="warn",
                            where=[{"kind": "lt", "field": b.timestamp, "value": "today"}] + open_where))
    b.row("top", stats)
    columns = [c.name for c in facts.columns if c.kind != "table"]
    if money and money not in columns:
        columns.append(money)
    b.flow.append(b.table("table", b.records("rows"), columns=columns or None))
    b.bulk("table")
    if b.timestamp:
        b.source("per_week", kind="series", by=b.timestamp, period="week")
        b.add("trend", {"type": "Trend", "props": {"label": "Per week", "source": "per_week"}})
    b.form("form")
    b.buttons("tools")
    return b.page(b.detail())


def _latest_text(b: _Build, eid: str) -> None:
    text = b.facts.first({"text", "field"})
    if b.facts.parts and text:
        b.source("latest", kind="latest", of=b.facts.parts[0].name, field=text)
        b.add(eid, {"type": "Text", "props": {"source": "latest"}})


def log(facts: SectionFacts) -> Interface:
    """Timeline of what happened · text of the latest."""
    b = _Build(facts)
    _latest_text(b, "latest_text")
    b.add("timeline", {"type": "Timeline", "props": {"source": b.records("rows"), "by": b.timestamp or "updated",
                                                     "fields": [c.name for c in facts.columns][:3]},
                       "on": {"open": _OPEN}})
    b.buttons("tools")
    return b.page({"fields": [c.name for c in facts.columns], "history": True,
                   "related": list(facts.related), "attachments": facts.has_attachments})


def schedule(facts: SectionFacts) -> Interface:
    """Text of the latest · timeline · a button that runs the part now."""
    b = _Build(facts)
    _latest_text(b, "latest_text")
    b.add("timeline", {"type": "Timeline", "props": {"source": b.records("rows"), "by": b.timestamp or "updated",
                                                     "fields": [c.name for c in facts.columns][:3]},
                       "on": {"open": _OPEN}})
    ids = [b.add(f"now_{i}", {"type": "Button", "props": {"label": f"{p.name} now"},
                              "on": {"press": {"action": "run_part", "params": {"part": p.name}}}}, flow=False)
           for i, p in enumerate(facts.parts)]
    b.row("tools", ids)
    return b.page({"fields": [c.name for c in facts.columns], "history": True,
                   "related": list(facts.related), "attachments": facts.has_attachments})


RECIPES: dict[str, Callable[[SectionFacts], Interface]] = {
    "pipeline": pipeline,
    "desk": desk,
    "ledger": ledger,
    "log": log,
    "schedule": schedule,
}


def choose(facts: SectionFacts) -> str:
    """The recipe the facts suggest when the author gave no usable hint."""
    if facts.first(NUMERIC_KINDS):
        return "ledger"
    if facts.stages:
        return "pipeline"
    if facts.has_store:
        return "desk"
    return "schedule" if facts.parts else "log"


def recipes_for(
    domain_hint: str | None,
    facts: SectionFacts,
    *,
    leads_with: str | None = None,
    buttons: list[dict] | None = None,
) -> Interface:
    """A recipe, then the author's adjustments in plain words: what to show
    first and which buttons the person would press (replacing the recipe's)."""
    recipe = RECIPES.get((domain_hint or "").strip().lower()) or RECIPES[choose(facts)]
    interface = recipe(facts)
    if leads_with:
        _lead_with(interface, leads_with)
    if buttons is not None:
        _replace_buttons(interface, facts, buttons)
    return interface


_STOP = frozenset({"the", "a", "an", "of", "on", "to", "you", "this", "per", "by", "in", "and", "with"})
_QUEUE_WORDS = frozenset({"waiting", "queue", "attention", "needs"})
_ATTENTION = [{"kind": "eq", "field": "state", "value": "attention"}]


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - _STOP


def _to_front(children: list[str], eid: str) -> None:
    children.remove(eid)
    children.insert(0, eid)


def _lead_with(interface: Interface, words: str) -> None:
    """"waiting on you" puts a Queue first; any other words move the block
    whose label matches best (and the Row holding it) to the top."""
    layout = interface.layout
    page = layout.elements[layout.root]
    want = _tokens(words)
    if want & _QUEUE_WORDS:
        queue = next((c for c in page.children if layout.elements[c].type == "Queue"), None)
        if queue is None:
            interface.sources.setdefault("waiting", Records.model_validate({"kind": "records", "where": _ATTENTION}))
            layout.elements["queue"] = Queue.model_validate(
                {"type": "Queue", "props": {"source": "waiting", "actions": _row_actions_of(layout)},
                 "on": {"open": _OPEN}}
            )
            queue = "queue"
            page.children.insert(0, queue)
        else:
            _to_front(page.children, queue)
        return
    best, score = None, 0
    for eid, el in layout.elements.items():
        label = getattr(getattr(el, "props", None), "label", None)
        if label and (n := len(_tokens(label) & want)) > score:
            best, score = eid, n
    if best is None:
        return
    for pid, el in layout.elements.items():
        if best in getattr(el, "children", []):
            _to_front(el.children, best)
            if pid != layout.root:
                _to_front(page.children, pid)
            return


def _row_actions_of(layout: Layout) -> list[dict]:
    """Reuse the row actions the recipe already wired onto its rows block."""
    for el in layout.elements.values():
        actions = getattr(getattr(el, "props", None), "actions", None)
        if actions:
            return [a.model_dump(by_alias=True, exclude_none=True) for a in actions]
    return []


def _press_for(does: str, label: str, facts: SectionFacts) -> dict | None:
    does = does.strip()
    if does.lower().startswith("run_part "):
        return {"action": "run_part", "params": {"part": does[len("run_part "):].strip()}}
    does = does.lower()
    if does == "ask":
        return {"action": "ask", "params": {"prompt": label}}
    if does == "export":
        return {"action": "export", "params": {}}
    # ponytail: "open sheet" needs a store-level open the grammar lacks; a row link field is the nearest.
    if does == "open sheet" and (link := facts.first({"link"})):
        return {"action": "open", "params": {"url": link}}
    return None


def _replace_buttons(interface: Interface, facts: SectionFacts, buttons: list[dict]) -> None:
    """The author's buttons stand in for the recipe's page buttons."""
    layout = interface.layout
    page = layout.elements[layout.root]
    for cid in list(page.children):
        el = layout.elements[cid]
        only_buttons = el.type == "Row" and all(layout.elements[c].type == "Button" for c in el.children)
        if el.type == "Button" or only_buttons:
            page.children.remove(cid)
    ids: list[str] = []
    for i, button in enumerate(buttons):
        label = str(button.get("label") or "").strip()
        press = _press_for(str(button.get("does") or ""), label, facts)
        if not label or press is None:
            continue
        eid = f"button_{i}"
        layout.elements[eid] = Button.model_validate(
            {"type": "Button", "props": {"label": label}, "on": {"press": press}}
        )
        ids.append(eid)
    if len(ids) >= 2:
        layout.elements["buttons"] = Row.model_validate({"type": "Row", "children": ids[:4]})
        page.children.append("buttons")
    elif ids:
        page.children.append(ids[0])
