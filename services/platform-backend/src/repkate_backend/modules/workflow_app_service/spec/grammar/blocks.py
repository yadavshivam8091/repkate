"""Blocks — the closed, data-aware component catalog (§4.3), as a flat
json-render style map: `Layout = {root, elements: {id: Element}}`.

Each block declares in class attributes what it NEEDS — the source kind, the
field kinds its props name, whether it may share a Row, whether it lives only
in Detail — and the validator reads those. Adding a block never touches the
validator. Positions, sizes and colours have no fields here, so they cannot
be authored (REGISTRY_LOCKED rule)."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .actions import ActionItem, Binding
from .expressions import Scalar, Visible
from .sources import GROUPABLE_KINDS, TABLE_KINDS, TIMESTAMP_KINDS, Sort, Source


def _cfg(example: dict) -> ConfigDict:
    return ConfigDict(extra="forbid", json_schema_extra={"example": example})


class _Props(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Block(BaseModel):
    #: Source kind the `source` prop must have; None = takes no source.
    NEEDS_SOURCE: ClassVar[str | None] = None
    #: Prop name → field kinds required (None = any existing field).
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {}
    #: May split a Row with siblings; wide-only blocks get a row of their own.
    ROW_SHAREABLE: ClassVar[bool] = False
    #: Only valid inside `detail`, never in the flow.
    DETAIL_ONLY: ClassVar[bool] = False
    #: `on` keys this block fires.
    EVENTS: ClassVar[frozenset[str]] = frozenset()
    #: Events the block is useless without (a Button that presses nothing).
    REQUIRED_EVENTS: ClassVar[frozenset[str]] = frozenset()

    visible: Visible | None = None
    on: dict[str, Binding] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known_events(self) -> _Block:
        unknown = set(self.on) - self.EVENTS
        if unknown:
            raise ValueError(f"{self.type} fires {sorted(self.EVENTS)}, not {sorted(unknown)}")
        return self

    @property
    def source_id(self) -> str | None:
        return getattr(getattr(self, "props", None), "source", None)


class _Container(_Block):
    children: list[str] = Field(min_length=1)


# ── Containers ──────────────────────────────────────────────────────────────


class Page(_Container):
    """The root: children stack top to bottom."""

    model_config = _cfg({"type": "Page", "children": ["top", "board"]})
    type: Literal["Page"]


class Row(_Container):
    """2–4 row-shareable blocks side by side, equal widths; stacks on phones."""

    model_config = _cfg({"type": "Row", "children": ["open", "won", "stale"]})
    type: Literal["Row"]


class GridProps(_Props):
    columns: Literal[2, 3] = 2


class Grid(_Container):
    """Children in a 2- or 3-column grid."""

    model_config = _cfg({"type": "Grid", "props": {"columns": 2}, "children": ["trend", "by_source"]})
    type: Literal["Grid"]
    props: GridProps = Field(default_factory=GridProps)


class Tab(_Props):
    label: str = Field(min_length=1)
    value: Scalar


class TabsProps(_Props):
    #: One per child, in order; selecting sets `state` to `value`.
    tabs: list[Tab] = Field(min_length=2)
    state: str = Field(pattern=r"^/[A-Za-z0-9_][A-Za-z0-9_/-]*$")


class Tabs(_Container):
    """One child per tab; the chosen tab's value is written to a state path."""

    model_config = _cfg(
        {"type": "Tabs", "children": ["open_table", "resolved_table"],
         "props": {"state": "/tab", "tabs": [{"label": "Open", "value": "open"},
                                            {"label": "Resolved", "value": "resolved"}]}}
    )
    type: Literal["Tabs"]
    props: TabsProps

    @model_validator(mode="after")
    def _one_child_per_tab(self) -> Tabs:
        if len(self.props.tabs) != len(self.children):
            raise ValueError("Tabs needs exactly one child per tab")
        return self


# ── Leaf blocks ─────────────────────────────────────────────────────────────


class TextProps(_Props):
    text: str | None = None
    #: A `latest` source.
    source: str | None = None

    @model_validator(mode="after")
    def _one_of(self) -> TextProps:
        if (self.text is None) == (self.source is None):
            raise ValueError("Text takes exactly one of text | source")
        return self


class Text(_Block):
    """A paragraph: fixed words, or the newest value a part produced."""

    model_config = _cfg({"type": "Text", "props": {"source": "last_summary"}})
    NEEDS_SOURCE = "latest"
    ROW_SHAREABLE = True
    type: Literal["Text"]
    props: TextProps


class StatProps(_Props):
    label: str = Field(min_length=1)
    source: str
    tone: Literal["plain", "warn", "good"] = "plain"


class Stat(_Block):
    """A headline number from an aggregate."""

    model_config = _cfg({"type": "Stat", "props": {"label": "Open leads", "source": "open"}})
    NEEDS_SOURCE = "aggregate"
    ROW_SHAREABLE = True
    type: Literal["Stat"]
    props: StatProps


class StagesProps(_Props):
    source: str


class Stages(_Block):
    """The stage strip with a count per stage; needs a section with stages."""

    model_config = _cfg({"type": "Stages", "props": {"source": "leads"}})
    NEEDS_SOURCE = "records"
    type: Literal["Stages"]
    props: StagesProps


class TrendProps(_Props):
    label: str = Field(min_length=1)
    source: str


class Trend(_Block):
    """Counts over time from a series source."""

    model_config = _cfg({"type": "Trend", "props": {"label": "New leads per week", "source": "per_week"}})
    NEEDS_SOURCE = "series"
    ROW_SHAREABLE = True
    type: Literal["Trend"]
    props: TrendProps


class BreakdownProps(_Props):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    label: str = Field(min_length=1)
    source: str
    as_: Literal["bars", "donut"] = Field(default="bars", alias="as")


class Breakdown(_Block):
    """Counts per group from a groups source, as bars or a donut."""

    model_config = _cfg(
        {"type": "Breakdown", "props": {"label": "By source", "source": "by_source", "as": "donut"}}
    )
    NEEDS_SOURCE = "groups"
    ROW_SHAREABLE = True
    type: Literal["Breakdown"]
    props: BreakdownProps


class TableProps(_Props):
    source: str
    columns: list[str] = Field(min_length=1)
    sort: Sort | None = None
    actions: list[ActionItem] = Field(default_factory=list)
    select: bool = False


class Table(_Block):
    """Rows in a table with row actions; row click fires `open`."""

    model_config = _cfg(
        {"type": "Table",
         "props": {"source": "orders", "columns": ["subject", "supplier", "amount", "due"],
                   "actions": [{"label": "Open PDF", "press": {"action": "open", "params": {"url": "pdf"}}}]},
         "on": {"open": {"action": "open", "params": {"record": {"$item": "key"}}}}}
    )
    NEEDS_SOURCE = "records"
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {"columns": None}
    EVENTS = frozenset({"open"})
    type: Literal["Table"]
    props: TableProps


class BoardProps(_Props):
    source: str
    #: `stage`, or a badge field.
    group: str = "stage"
    card: list[str] = Field(min_length=1, max_length=4)
    actions: list[ActionItem] = Field(default_factory=list)


class Board(_Block):
    """Cards in lanes grouped by stage or a badge field; dragging fires `move`."""

    model_config = _cfg(
        {"type": "Board",
         "props": {"source": "leads", "group": "stage", "card": ["subject", "owner", "last_follow_up"]},
         "on": {"open": {"action": "open", "params": {"record": {"$item": "key"}}},
                "move": {"action": "move_stage"}}}
    )
    NEEDS_SOURCE = "records"
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {"group": GROUPABLE_KINDS, "card": None}
    EVENTS = frozenset({"open", "move"})
    type: Literal["Board"]
    props: BoardProps


class CardsProps(_Props):
    source: str
    fields: list[str] = Field(min_length=2, max_length=4)
    actions: list[ActionItem] = Field(default_factory=list)


class Cards(_Block):
    """Rows as a card grid showing 2–4 fields."""

    model_config = _cfg({"type": "Cards", "props": {"source": "suppliers", "fields": ["subject", "city"]}})
    NEEDS_SOURCE = "records"
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {"fields": None}
    EVENTS = frozenset({"open"})
    type: Literal["Cards"]
    props: CardsProps


class TimelineProps(_Props):
    source: str
    #: The timestamp field rows are ordered by.
    by: str = "updated"
    fields: list[str] = Field(default_factory=list)


class Timeline(_Block):
    """Rows as a dated list, newest first."""

    model_config = _cfg({"type": "Timeline", "props": {"source": "sent", "by": "updated", "fields": ["subject", "state"]}})
    NEEDS_SOURCE = "records"
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {"by": TIMESTAMP_KINDS, "fields": None}
    EVENTS = frozenset({"open"})
    type: Literal["Timeline"]
    props: TimelineProps


class QueueProps(_Props):
    source: str
    actions: list[ActionItem] = Field(default_factory=list)


class Queue(_Block):
    """Rows needing a person, with their actions inline (approve, reply)."""

    model_config = _cfg(
        {"type": "Queue",
         "props": {"source": "waiting", "actions": [{"label": "Approve", "press": {"action": "answer"}}]}}
    )
    NEEDS_SOURCE = "records"
    EVENTS = frozenset({"open"})
    type: Literal["Queue"]
    props: QueueProps


class SubTableProps(_Props):
    #: A `table`-kind field on the record.
    field: str
    columns: list[str] = Field(min_length=1)


class SubTable(_Block):
    """A nested list on the record (line items). Detail only."""

    model_config = _cfg({"type": "SubTable", "props": {"field": "lines", "columns": ["item", "qty", "amount"]}})
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {"field": TABLE_KINDS}
    DETAIL_ONLY = True
    type: Literal["SubTable"]
    props: SubTableProps


class FormProps(_Props):
    label: str = Field(min_length=1)
    #: `set_by: person` columns for `add`; a part's inputs for `run_part`.
    fields: list[str] = Field(min_length=1)


class Form(_Block):
    """Fields and a submit; `on.submit` is `add` or `run_part`."""

    model_config = _cfg(
        {"type": "Form", "props": {"label": "Add lead", "fields": ["subject", "contact", "source"]},
         "on": {"submit": {"action": "add"}}}
    )
    ROW_SHAREABLE = True
    EVENTS = frozenset({"submit"})
    REQUIRED_EVENTS = frozenset({"submit"})
    type: Literal["Form"]
    props: FormProps


class ButtonProps(_Props):
    label: str = Field(min_length=1)
    #: `row` buttons render per row and may use `$item`.
    scope: Literal["page", "row"] = "page"


class Button(_Block):
    """A button; `on.press` is the action."""

    model_config = _cfg(
        {"type": "Button", "props": {"label": "Monday summary"},
         "on": {"press": {"action": "run_part", "params": {"part": "Monday summary"}}}}
    )
    ROW_SHAREABLE = True
    EVENTS = frozenset({"press"})
    REQUIRED_EVENTS = frozenset({"press"})
    type: Literal["Button"]
    props: ButtonProps


class Attachments(_Block):
    """Files the automations produced for this record. Detail only."""

    model_config = _cfg({"type": "Attachments"})
    DETAIL_ONLY = True
    type: Literal["Attachments"]


Element = Annotated[
    Page | Row | Grid | Tabs | Text | Stat | Stages | Trend | Breakdown | Table | Board
    | Cards | Timeline | Queue | SubTable | Form | Button | Attachments,
    Field(discriminator="type"),
]

BLOCKS: dict[str, type[_Block]] = {
    cls.model_fields["type"].annotation.__args__[0]: cls  # type: ignore[union-attr]
    for cls in (
        Page, Row, Grid, Tabs, Text, Stat, Stages, Trend, Breakdown, Table, Board,
        Cards, Timeline, Queue, SubTable, Form, Button, Attachments,
    )
}

CONTAINERS = frozenset({"Page", "Row", "Grid", "Tabs"})


class Layout(BaseModel):
    """The flow: a root id and a flat id → element map. `state` declares every
    client-state path (`/tab`, `/filters/owner`) with its default."""

    model_config = _cfg(
        {"root": "page", "state": {"/tab": "open"},
         "elements": {"page": {"type": "Page", "children": ["open"]},
                      "open": {"type": "Stat", "props": {"label": "Open", "source": "open"}}}}
    )
    root: str
    elements: dict[str, Element]
    state: dict[str, Scalar | None] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _tree(self) -> Layout:
        if self.root not in self.elements:
            raise ValueError(f"root {self.root!r} is not an element")
        parents: dict[str, str] = {}
        for parent_id, element in self.elements.items():
            for child_id in getattr(element, "children", []) or []:
                child = self.elements.get(child_id)
                if child is None:
                    raise ValueError(f"{parent_id!r} lists unknown child {child_id!r}")
                if child_id in parents or child_id == self.root:
                    raise ValueError(f"{child_id!r} appears under more than one parent")
                if child.DETAIL_ONLY:
                    raise ValueError(f"{child.type} {child_id!r} belongs in detail, not the flow")
                if element.type == "Row" and not child.ROW_SHAREABLE:
                    raise ValueError(
                        f"{child.type} {child_id!r} is wide-only and cannot sit inside Row {parent_id!r}"
                    )
                parents[child_id] = parent_id
        return self


class Detail(BaseModel):
    """What opens on a row click: fields, the record's own history, its files,
    nested tables and actions. Not in the flow."""

    model_config = _cfg(
        {"fields": ["contact", "source", "notes"], "history": True, "attachments": True,
         "comments": True, "subtables": ["lines"], "related": ["Complaints"],
         "actions": [{"label": "Approve", "press": {"action": "answer"}}]}
    )
    fields: list[str] = Field(default_factory=list)
    history: bool = False
    attachments: bool = False
    #: A thread beside the record, so a team can talk where the work is.
    comments: bool = False
    #: `table`-kind fields shown as SubTables.
    subtables: list[str] = Field(default_factory=list)
    #: Other sections whose rows belong to this record, by name — each drawn as
    #: a small read-only table headed in that section's own words.
    related: list[str] = Field(default_factory=list)
    actions: list[ActionItem] = Field(default_factory=list)


class Interface(BaseModel):
    """A section's (or the overview's) composed interface: the sources a page
    reads, the layout, and the detail that opens from it."""

    model_config = ConfigDict(extra="forbid")
    sources: dict[str, Source] = Field(default_factory=dict)
    layout: Layout
    detail: Detail | None = None
