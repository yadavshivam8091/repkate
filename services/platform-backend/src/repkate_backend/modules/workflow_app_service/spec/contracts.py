"""app.v1 — the rendering grammar, and the transformer that feeds it.

Locked design: `docs/architecture/workflows-as-app/REGISTRY_LOCKED.md`.

Three contracts, and the split between them IS the architecture:

* **AppSpec / SectionSpec** know the SHAPE. They may not contain a workflow id,
  a step id, a binding path, or anything spatial. Change the workflow and these
  stay valid; change these and no stored data is touched.
* **Transformer** knows the WORKFLOW — 100% of the coupling, in two halves:
  `out` maps run results to an AppRecord at write time, `in` maps a user action
  back to run inputs.
* **AppRecord** is the only shape crossing from data to presentation.

Three levels of decision, enforced by the types:

* archetype  — CODE decides (a stable subject exists, or it doesn't)
* variant    — the model picks how a region renders
* content    — the model writes labels, columns, filters, wording

Nothing here can express a size, a colour, a position or an ordering: those
fields do not exist, so the design system keeps them.

v1.1 additions, same grammar tag (all optional-with-defaults, so every stored
spec still parses — a tag bump would orphan them for nothing):

* **semantic field kinds** — `currency`, `timestamp`, `person`, … A kind is a TAG
  the model picks from a closed list; the design system owns what each one
  looks like (money is tabular, right-aligned, Indian-grouped — the spec cannot
  say any of that). The validator type-checks every tag against the bound
  path's declared type, so "currency" on a string is refused at design time.
* **`feed` collection variant** — who / when / what, for sections whose rows
  are messages rather than ledger lines. Roles name AppRecord fields, so the
  spec still never carries a path.
* **section `summary`** — one authored slot showing a computed digest off the
  newest row. The VALUE is a workflow output; the spec only names the field.

Reserved from v1 because adding them later would be breaking: `requires`
(permission gate), `data` (server-side capability reads), `extensions`
(named registry extensions), `pages` (dashboards).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .grammar.blocks import Detail, Layout
from .grammar.facts import Relation
from .grammar.sources import Source

SPEC_GRAMMAR: Literal["app.v1"] = "app.v1"

_Aggregate = Literal[
    "count(rows)",
    "count(rows[ok])",
    "count(rows[attention])",
    "count(rows[pending])",
]

# ── AppRecord — the data/presentation boundary ──────────────────────────────


class RecordOutput(BaseModel):
    """Something a run produced for this subject."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["file", "message", "record", "link"]
    label: str
    ref: str | None = None


class AppRecord(BaseModel):
    """One row, in business language. No run id, no step name, ever."""

    model_config = ConfigDict(extra="forbid")

    subject: str
    title: str | None = None
    stage: str | None = None
    stage_label: str | None = None
    state: Literal["ok", "attention", "pending"] = "pending"
    updated_at: str | None = None
    fields: dict[str, Any] = Field(default_factory=dict)
    outputs: list[RecordOutput] = Field(default_factory=list)


# ── Transformer — all workflow coupling ─────────────────────────────────────


class StageRule(BaseModel):
    """A step finishing means the subject reached a stage."""

    model_config = ConfigDict(extra="forbid")

    step: str
    stage: str
    label: str
    state: Literal["ok", "attention", "pending"] = "ok"
    #: `person` = a store column people move by hand; `automation` = step-reached.
    set_by: Literal["person", "automation"] = "automation"


class TransformOut(BaseModel):
    """Run results → AppRecord. Applied at WRITE time, pinned to a version."""

    model_config = ConfigDict(extra="forbid")

    #: Row identity — `{{$.trigger.x}}` or `{{$.inputs.x}}` only. Never an
    #: optional step output: a key that can be null splits or orphans rows.
    subject: str
    title: str | None = None
    stages: list[StageRule] = Field(default_factory=list)
    #: Business values kept on the row: name → binding path.
    fields: dict[str, str] = Field(default_factory=dict)
    #: Step ids whose output is a produced artifact worth listing.
    outputs: list[str] = Field(default_factory=list)


class TransformIn(BaseModel):
    """App action → run inputs. Keyed by action id; each maps a workflow input
    name to an `{{$.action.<field>}}` reference."""

    model_config = ConfigDict(extra="forbid")

    actions: dict[str, dict[str, str]] = Field(default_factory=dict)


class StoreLocation(BaseModel):
    """Where a section's rows live. Pinned (`params`: the ids, keyed by the
    catalog's `list_rows` input names) or named (`names`: the words the person
    used, turned into ids at read time by the catalog's `find` actions) — most
    workflows look their sheet up by name, so both forms are first class."""

    model_config = ConfigDict(extra="forbid")

    connector: str
    params: dict[str, str] = Field(default_factory=dict)
    #: Name key (a finder's `store.name`) → the name the person gave.
    names: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _pinned_or_named(self) -> StoreLocation:
        if not self.params and not self.names:
            raise ValueError("a store location needs params or names")
        return self


class TransformStore(BaseModel):
    """Store rows → AppRecord. Replaces run→row derivation for storage sections
    (INTERFACE_SPEC_V2 §3): the store is the truth, runs only annotate."""

    model_config = ConfigDict(extra="forbid")

    location: StoreLocation
    #: Store column shown as the row's subject.
    key: str
    #: AppRecord field name → store column. Matched case/space-insensitively.
    columns: dict[str, str] = Field(default_factory=dict)
    #: Store column holding the person-set stage, when the plan has stages.
    stage: str | None = None


class Transformer(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    out: TransformOut
    in_: TransformIn = Field(default_factory=TransformIn, alias="in")
    #: Set for storage sections at design time; None keeps run projection.
    store: TransformStore | None = None


# ── Spec pieces — shape only ────────────────────────────────────────────────


class Tile(BaseModel):
    """A headline number. `value` is a closed aggregate, never an expression."""

    model_config = ConfigDict(extra="forbid")

    label: str
    value: _Aggregate
    #: Semantic, not colour — the design system decides what "warn" looks like.
    tone: Literal["plain", "warn", "good"] = "plain"


#: What each semantic kind may bind to, by the path's declared JSON type. The
#: validator enforces this, which is what makes a kind a safe thing to hand the
#: model: a wrong tag is refused at design time instead of rendering "₹NaN".
#: `field` is deliberately absent — it is the untyped floor and binds anything.
FIELD_KIND_TYPES: dict[str, frozenset[str]] = {
    "currency": frozenset({"number", "integer"}),
    "quantity": frozenset({"number", "integer"}),
    "timestamp": frozenset({"string"}),
    "person": frozenset({"string"}),
    "phone": frozenset({"string"}),
    "email": frozenset({"string"}),
    "reference": frozenset({"string"}),
    "text": frozenset({"string"}),
    "badge": frozenset({"string"}),
    "link": frozenset({"string"}),
    "table": frozenset({"array"}),
}


class FieldSpec(BaseModel):
    """A column. Names an AppRecord field, never a path."""

    model_config = ConfigDict(extra="forbid")

    name: str
    label: str
    #: `subject`/`stage`/`updated`/`state` are AppRecord natives; everything
    #: else reads `record.fields[name]`. The semantic kinds tell the design
    #: system WHAT the value is — never how to draw it: money is always
    #: tabular, right-aligned and Indian-grouped because the renderer says so,
    #: and no spec can say otherwise. `field` is the untyped floor.
    kind: Literal[
        "subject",
        "stage",
        "updated",
        "state",
        "field",
        "currency",
        "quantity",
        "timestamp",
        "person",
        "phone",
        "email",
        "reference",
        "text",
        "badge",
        "link",
        "table",
    ] = "field"
    #: Who writes this value: people (the app may `edit` it) or automations.
    set_by: Literal["person", "automation"] = "automation"


class Filter(BaseModel):
    """A filter chip. The MECHANISM is fixed; the spec says which axes exist."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["stage", "state", "date_range", "field"]
    label: str
    field: str | None = None


class Controls(BaseModel):
    """Region ③. Search is always on and is not configurable."""

    model_config = ConfigDict(extra="forbid")

    filters: list[Filter] = Field(default_factory=list)


class RowAction(BaseModel):
    """A per-row action, phrased as the job ("Send reminder")."""

    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    style: Literal["default", "danger"] = "default"
    #: What the click opens. `danger` always confirms regardless of this.
    opens: Literal["none", "confirm", "form"] = "none"
    #: Copy for the confirm dialog; the buttons themselves are fixed.
    confirm_question: str | None = None
    requires: str | None = None


class FormField(BaseModel):
    """One input of the section's action. Type comes from the workflow's
    declared input; only the label is authored."""

    model_config = ConfigDict(extra="forbid")

    name: str
    label: str


class ActionSpec(BaseModel):
    """Region ⑤. Phrased as the job — "Add prospect", never "Run workflow"."""

    model_config = ConfigDict(extra="forbid")

    id: str = "add"
    label: str
    fields: list[FormField] = Field(default_factory=list)
    requires: str | None = None


# ── Collection variants (region ④) ──────────────────────────────────────────


class TableView(BaseModel):
    """Rows in a table. The default, and right for most sections."""

    model_config = ConfigDict(extra="forbid")

    variant: Literal["table"] = "table"
    columns: list[FieldSpec]
    empty_label: str = "Nothing here yet."
    default_sort: Literal["updated_desc", "updated_asc", "subject_asc"] = "updated_desc"
    actions: list[RowAction] = Field(default_factory=list)


class BoardView(BaseModel):
    """Cards in lanes. Use when rows age through buckets — money recovery,
    pipelines — where the lane itself carries the meaning."""

    model_config = ConfigDict(extra="forbid")

    variant: Literal["board"] = "board"
    #: AppRecord field the lanes group by.
    lane_field: str
    lanes: list[str]
    card_fields: list[FieldSpec] = Field(default_factory=list)
    empty_label: str = "Nothing here yet."
    actions: list[RowAction] = Field(default_factory=list)


class FeedView(BaseModel):
    """Rows as messages — who said what, when. For sections whose rows arrive
    as communication (WhatsApp, Slack, email, reviews), where a table would
    bury the one thing that matters: the words.

    Roles NAME AppRecord fields, exactly as columns do — the spec still never
    carries a path. Layout (bubble, spacing, order) is the renderer's.
    """

    model_config = ConfigDict(extra="forbid")

    variant: Literal["feed"] = "feed"
    #: The message text. The one required role — a feed with no body is a table.
    body: str
    #: Who it came from. Omitted when the source has no author worth naming.
    who: str | None = None
    #: When it happened. Omitted falls back to the row's own `updated_at`.
    when: str | None = None
    #: A short badge per row — a channel, a rating, an intent.
    tag: str | None = None
    empty_label: str = "Nothing here yet."
    actions: list[RowAction] = Field(default_factory=list)


Collection = Annotated[TableView | BoardView | FeedView, Field(discriminator="variant")]


class SummarySpec(BaseModel):
    """Region ①½ — one computed digest above the rows, off the NEWEST row.

    The value is a workflow output (a compose or agent step's text); the spec
    only names which AppRecord field holds it. The model cannot write the
    digest here — only decide that it is worth showing, and what to call it.
    """

    model_config = ConfigDict(extra="forbid")

    field: str
    label: str


# ── Sections — archetype fixes the regions ──────────────────────────────────


class TrackerSection(BaseModel):
    """A section that tracks THINGS. Only possible when the workflow has a
    stable subject; code decides that, not the model."""

    model_config = ConfigDict(extra="forbid")

    grammar: Literal["app.v1"] = SPEC_GRAMMAR
    archetype: Literal["tracker"] = "tracker"
    #: What one row is called, in the user's words: "Prospect", "Client".
    entity_label: str
    tiles: list[Tile] = Field(default_factory=list)
    summary: SummarySpec | None = None
    controls: Controls | None = None
    collection: Collection
    action: ActionSpec | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    extensions: list[str] = Field(default_factory=list)
    #: interface.v2 — absent means the default layout (`spec/layout.py`).
    sources: dict[str, Source] = Field(default_factory=dict)
    layout: Layout | None = None
    detail: Detail | None = None
    #: Which of this section's columns hold another section's key (§7). Shape,
    #: not composition — a link is where the DATA points, like `store`, so it
    #: lives here and not in interface.v2 (the browser never resolves one).
    relations: list[Relation] = Field(default_factory=list)


class UtilitySection(BaseModel):
    """Fire-and-forget work: a form and what it has done lately. Used when no
    stable subject exists — never forced into a table of runs."""

    model_config = ConfigDict(extra="forbid")

    grammar: Literal["app.v1"] = SPEC_GRAMMAR
    archetype: Literal["utility"] = "utility"
    entity_label: str = "Run"
    form: ActionSpec
    history: TableView
    data: dict[str, Any] = Field(default_factory=dict)
    extensions: list[str] = Field(default_factory=list)
    #: interface.v2 — absent means the default layout (`spec/layout.py`).
    sources: dict[str, Source] = Field(default_factory=dict)
    layout: Layout | None = None
    detail: Detail | None = None
    #: Which of this section's columns hold another section's key (§7). Shape,
    #: not composition — a link is where the DATA points, like `store`, so it
    #: lives here and not in interface.v2 (the browser never resolves one).
    relations: list[Relation] = Field(default_factory=list)


SectionSpec = Annotated[TrackerSection | UtilitySection, Field(discriminator="archetype")]


class Overview(BaseModel):
    """The app's home page, composed (interface.v2). Sources must name a section."""

    model_config = ConfigDict(extra="forbid")

    sources: dict[str, Source] = Field(default_factory=dict)
    layout: Layout


class AppSpec(BaseModel):
    """App-level chrome. Sections carry their own specs."""

    model_config = ConfigDict(extra="forbid")

    grammar: Literal["app.v1"] = SPEC_GRAMMAR
    name: str
    tiles: list[Tile] = Field(default_factory=list)
    #: Absent means today's fixed home (tiles + section list).
    overview: Overview | None = None
    #: RESERVED — extra pages (dashboards) beyond home + sections.
    pages: list[dict[str, Any]] = Field(default_factory=list)
