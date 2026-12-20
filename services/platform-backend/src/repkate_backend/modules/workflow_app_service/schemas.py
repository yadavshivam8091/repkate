"""Workflow-app request/response contracts.

`AppViewOut` is the whole server-rendered payload: it is assembled backend-side
and consumed by an RSC page, never by the browser. Nothing here carries a
binding path, workflow step id, or spec fragment.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from repkate_backend.shared.interactions import ClarificationItem

from .constants import COMMENT_MAX_LENGTH, AppStatus

# ── Requests ────────────────────────────────────────────────────────────────


class SectionCreate(BaseModel):
    """One section: an existing workflow, a template to create one from, or a
    single connector/agent capability.

    A template is instantiated as a DRAFT with whatever the caller already
    filled in — the same act the template card performs, so a user assembling an
    app from three templates never has to create three workflows first and come
    back.

    A capability is the smallest section there is: one action, its own inputs
    ("Look up a GSTIN", "Draft a reply"). It becomes a one-step workflow, so
    from here on it is indistinguishable from any other section — same runs,
    same rows, same publish.
    """

    name: str = Field(min_length=1, max_length=200)
    #: Exactly one of these three. A draft workflow is a legal section; it
    #: simply reads `is_live: false` until it publishes.
    workflow_id: str | None = Field(default=None, min_length=1, max_length=80)
    template_id: str | None = Field(default=None, min_length=1, max_length=120)
    #: A `connector.*` / `agent.* `/ `browser.*` capability ref.
    capability_ref: str | None = Field(default=None, min_length=3, max_length=240)
    #: Applied to the new workflow when `template_id` is used — the card's
    #: filled-in values and any steps the user dropped.
    operations: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    #: What the person filled in for a `capability_ref` section. A filled field
    #: becomes that input's default and the section's form stops asking for it;
    #: anything left out is asked on every run. That absence is the whole
    #: "fix it or ask each time" decision, so there is no flag beside it.
    values: dict[str, Any] = Field(default_factory=dict)
    icon: str | None = Field(default=None, max_length=60)
    #: A section PLANNED in the builder: shown to the person before any part
    #: exists, from this spec, so they accept an app they can see. Exclusive
    #: with every source — the part that will feed it is attached later.
    planned_spec: dict[str, Any] | None = None

    @model_validator(mode="after")
    def check_source(self) -> SectionCreate:
        given = [
            name
            for name, value in (
                ("workflow_id", self.workflow_id),
                ("template_id", self.template_id),
                ("capability_ref", self.capability_ref),
            )
            if value
        ]
        if self.planned_spec is not None:
            if given:
                raise ValueError("a planned section names no source yet")
            return self
        if len(given) != 1:
            raise ValueError(
                "give exactly one of workflow_id, template_id or capability_ref"
                + (f" — got {', '.join(given)}" if given else "")
            )
        if self.operations and not self.template_id:
            raise ValueError("operations only apply when creating from a template")
        if self.values and not self.capability_ref:
            raise ValueError("values only apply when creating from a capability")
        return self


class AppCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    #: Start it as a DRAFT — it exists, so the work survives a closed tab, a
    #: different device and the OAuth round trip connecting an account needs,
    #: but it stays out of the gallery and cannot be switched on until it has
    #: something in it. The builder creates one of these at its first step and
    #: activates it at the last.
    draft: bool = False
    description: str | None = Field(default=None, max_length=2000)
    icon: str | None = Field(default=None, max_length=60)
    accent: str | None = Field(default=None, max_length=40)
    #: P1: one workflow per section, named by the user. Grouping suggestions
    #: arrive in P5 and only change how this list is proposed.
    sections: list[SectionCreate] = Field(default_factory=list, max_length=50)
    #: App-level chrome (`ProductApp.spec`). The app author writes what it
    #: agreed with the user before any section exists — `entity`, `stages`,
    #: `intake` — so a draft app with no pieces yet still records what it is
    #: for. Free-form JSON; nothing validates app-level spec today.
    spec: dict[str, Any] = Field(default_factory=dict)


class PinRequest(BaseModel):
    pinned: bool


class AppUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    icon: str | None = Field(default=None, max_length=60)
    accent: str | None = Field(default=None, max_length=40)


class SectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    icon: str | None = Field(default=None, max_length=60)
    position: int | None = Field(default=None, ge=0)


class InstallRequest(BaseModel):
    #: Land it as a DRAFT, for the builder: the copy is made now — that is what
    #: "install" is — but it stays unfinished business until the last step
    #: activates it, so an abandoned install is visibly yours to finish or
    #: throw away rather than a live app nobody meant to make.
    draft: bool = False
    """What to install from a public app. Empty `sections` means all of them —
    the user can drop the ones they don't want before installing."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    sections: list[str] = Field(default_factory=list, max_length=50)
    #: What each section's setup card collected, keyed by section id. The copy
    #: is created WITH these, so an installed app is not a set of drafts full of
    #: blanks the user already answered.
    operations: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)


class GallerySectionSetupOut(BaseModel):
    """One section's setup plan, before anything is copied.

    The template id stays server-side deliberately: a public app describes what
    it does, never what it is built on.
    """

    section_id: str
    name: str
    #: The plan, for rendering — the same shape the chat card receives.
    operations: list[dict[str, Any]] = Field(default_factory=list)
    changes: list[dict[str, Any]] = Field(default_factory=list)
    missing: list[ClarificationItem] = Field(default_factory=list)
    #: Set when this section cannot be copied at all (hand-built, or its template
    #: no longer validates). The screen offers installing the rest.
    error: str | None = None


class InboxRespondRequest(BaseModel):
    """The answer to one waiting item — an approval decision, a code, a value.
    Shape is the interaction's own; this module only carries it."""

    response: dict[str, Any] = Field(default_factory=dict)


#: The marketplace vocabulary, identical to the one `workflow_template.category`
#: already uses. Closed on the way IN so nine categories cannot become fifteen
#: through free text — `inventory`, `Inventory` and `stock` are one shelf, and a
#: text field is how they become three. Responses stay `str`: an app categorised
#: before this existed has to remain readable.
AppCategory = Literal[
    "operations",
    "accounting",
    "sales",
    "customer",
    "payments",
    "people",
    "tax",
    "compliance",
    "logistics",
]


class PublishToGalleryRequest(BaseModel):
    public: bool = True
    category: AppCategory | None = None


class RunSectionRequest(BaseModel):
    inputs: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)


# ── Responses ───────────────────────────────────────────────────────────────


class AppListSectionOut(BaseModel):
    """A section as the MANAGEMENT list shows it: the name, and whether it
    works. No workflow id — that belongs to setup, not to a list."""

    id: str
    name: str
    is_live: bool


class AppListItemOut(BaseModel):
    id: str
    slug: str
    name: str
    description: str | None
    icon: str | None
    accent: str | None
    status: AppStatus
    section_count: int
    #: True when any section's workflow is unpublished — the gallery's ⚠.
    has_dormant_section: bool = False
    #: Per-section state. Free: list_apps already walks every section to compute
    #: `has_dormant_section`, and previously discarded the detail — which left
    #: the UI able to say "something is wrong" but never WHICH part.
    sections: list[AppListSectionOut] = Field(default_factory=list)
    #: True when this app was INSTALLED from the marketplace rather than built
    #: here. Provenance, not status — an installed copy is fully yours, but
    #: "which of these did we write ourselves?" is a real question and the
    #: column (`installed_from`) already answered it internally.
    is_installed: bool = False
    #: True when this app is listed publicly. Drives the "unlist" affordance.
    is_published: bool = False
    #: Its marketplace category, so the listing dialog opens on what it already
    #: says rather than making the owner re-choose. `str`, not the closed set
    #: below: rows predating the vocabulary must still be readable.
    category: str | None = None
    #: In the team's sidebar. Per account — see the column's note.
    pinned: bool = False
    #: What the app is made of, as a number. Bumped only by shape changes — a
    #: part added or removed, a section re-designed, activation — never by a
    #: rename or a re-order.
    version: int = 1
    updated_at: datetime | None = None
    #: The actor id, not a name. Names live behind PII encryption in another
    #: module, and "you" versus "a teammate" is the question a card actually
    #: answers — resolving real names would cost a cross-module port and a
    #: decrypt per row for a line nobody reads twice.
    created_by: str | None = None
    updated_by: str | None = None


class GallerySectionOut(BaseModel):
    """A section of a public app, as the gallery lists it. No workflow id — the
    gallery describes what the app does, never what it is built on."""

    id: str
    name: str
    icon: str | None = None


class GalleryItemOut(BaseModel):
    id: str
    name: str
    description: str | None
    icon: str | None
    accent: str | None
    category: str | None
    #: This account already installed it — the card offers opening, not installing.
    installed: bool = False
    #: This account published it. Yours to unlist, and installing your own is
    #: allowed but rarely what you meant.
    is_mine: bool = False
    #: Promoted by whoever curates the marketplace — never by the publisher.
    featured: bool = False
    sections: list[GallerySectionOut] = Field(default_factory=list)
    #: Connector slugs this app touches, across all its parts. The question
    #: people ask second, after "what does it do".
    providers: list[str] = Field(default_factory=list)
    #: Steps across every part — a rough size, not a promise about any one part.
    step_count: int = 0
    #: How many teams are running a copy. Only live installs count: an archived
    #: copy is not usage, and a draft is somebody halfway through deciding.
    install_count: int = 0


class InboxItemOut(BaseModel):
    """One thing waiting on a human, in the app's words.

    `kind` is a closed set so the renderer stays finite: the machine's own
    interaction types never reach a screen.
    """

    id: str
    #: approval | sign_in | code | connect | input
    kind: str
    title: str
    detail: str | None = None
    section_id: str | None = None
    section_name: str | None = None
    #: Drives the countdown sort — an OTP that dies in 90s outranks everything.
    expires_at: datetime | None = None


class SetupSectionOut(BaseModel):
    """A section as the PLATFORM sees it while switching an app on.

    This is the one response that carries a workflow id, and deliberately so:
    setup is platform chrome, where connecting an account and editing steps are
    exactly the words the user needs. The app surface itself never sees this.
    """

    section_id: str
    name: str
    workflow_id: str | None
    #: Live means published — the section works. Otherwise it is still a draft.
    is_live: bool
    design_status: str


class SectionPublishOut(BaseModel):
    """How one section fared when the app was switched on."""

    section_id: str
    name: str
    #: True when its workflow is live — including sections that already were.
    live: bool
    #: Why it did not go live. None when it did, or when it was already live.
    error: str | None = None


class AppPublishOut(BaseModel):
    """The result of pressing Publish.

    `outstanding` is the union across every section, DEDUPED by key: two sections
    both needing Gmail is one thing to connect, asked once. When it is non-empty
    nothing was published — going halfway would leave an app that is live in
    parts, which is not a state a user should ever be in.
    """

    live: bool
    sections: list[SectionPublishOut] = Field(default_factory=list)
    outstanding: list[ClarificationItem] = Field(default_factory=list)


class AppRecordOut(BaseModel):
    """One row, in business language. The ONLY shape the renderer receives —
    it carries no step name or machine status."""

    #: Opaque row handle for row-level calls (expand). Never rendered, and the
    #: view payload stays server-side (RSC), so it crosses no user boundary.
    ref: str = ""
    subject: str
    title: str | None = None
    stage: str | None = None
    stage_label: str | None = None
    state: str = "pending"
    updated_at: datetime | None = None
    fields: dict[str, Any] = Field(default_factory=dict)


class StageTileOut(BaseModel):
    """One "12 at Interview" number — lens-named, SQL-counted."""

    label: str
    count: int


class TimelineEntryOut(BaseModel):
    """One milestone of an expanded row: the lens's label, never a step name."""

    label: str
    #: done | failed | upcoming — a milestone this row's era never had simply
    #: reads upcoming, which is how old rows show a shortened, honest timeline.
    state: str
    at: datetime | None = None


class ActivityEntryOut(BaseModel):
    """One line in an app's story, in the app's words.

    Two kinds of thing land here and the reader should not have to care which:
    a RUN (the app doing its work) and a DECISION (a person doing theirs). The
    `kind` is what lets the renderer show a step trail for one and an actor for
    the other; everything else is the same shape.
    """

    id: str
    #: `run` | `decision`
    kind: str
    #: The sentence, already written — a feed renders, it never composes.
    summary: str
    at: datetime
    #: `ok` | `attention` | `pending` — a run's outcome in business words. None
    #: for a decision, which has no outcome beyond having been made.
    state: str | None = None
    section_id: str | None = None
    section_name: str | None = None
    #: WHO, for a decision — the id, never a name, exactly as the platform's
    #: own activity feed sends it: the caller compares it to their own and
    #: renders "you" or "a teammate", so no screen has to resolve a name and no
    #: response carries one. Null for a run the app started itself.
    actor_user_id: str | None = None
    #: The label for a NON-human actor (a scheduler, the publish worker).
    #: `actor_label` is documented as being for exactly that, so a person's
    #: name never appears here.
    actor_label: str | None = None
    #: The run's milestones, same shape the expanded row shows — the lens's
    #: labels, never step names. Empty for a decision, and for a run whose
    #: section has no lens yet.
    steps: list[TimelineEntryOut] = Field(default_factory=list)


class RowDetailOut(BaseModel):
    """A row, expanded: the record plus its milestone timeline."""

    record: AppRecordOut
    timeline: list[TimelineEntryOut] = Field(default_factory=list)


class RowsPageOut(BaseModel):
    """One keyset page of a section's rows. `next_cursor` is opaque; None
    means the history is exhausted."""

    rows: list[AppRecordOut] = Field(default_factory=list)
    next_cursor: str | None = None
    #: Plain sentence when the store did not answer; rows are then empty.
    error: str | None = None


class SeriesPointOut(BaseModel):
    """One point of a `series` source; `split` set when the source splits."""

    bucket: str
    value: int | float
    split: str | None = None


class GroupOut(BaseModel):
    """One bar of a `groups` source."""

    key: str
    label: str
    value: int | float


class SourceResultOut(BaseModel):
    """A resolved source (INTERFACE_SPEC_V2 §4.2): the field for its kind is
    set, the rest stay None. `error` is a plain sentence, never a trace."""

    kind: str
    value: int | float | None = None
    series: list[SeriesPointOut] | None = None
    groups: list[GroupOut] | None = None
    rows: list[AppRecordOut] | None = None
    next_cursor: str | None = None
    text: str | None = None
    error: str | None = None


class SourcesOut(BaseModel):
    sources: dict[str, SourceResultOut] = Field(default_factory=dict)


class HistoryEventOut(BaseModel):
    """One automation touch on a record: a stage label or the part's name."""

    at: datetime | None = None
    label: str
    state: str
    part: str


class HistoryOut(BaseModel):
    events: list[HistoryEventOut] = Field(default_factory=list)
    error: str | None = None


class RelatedGroupOut(BaseModel):
    """One other section's rows that belong to the open record (§7). Read-only:
    the app follows a link, it does not write across one."""

    #: The other section's id, so clicking a row opens it there.
    section: str
    #: Its own words, as the list is headed ("Complaints").
    name: str
    #: What one of ITS rows is called, for the empty state.
    entity: str
    rows: list[AppRecordOut] = Field(default_factory=list)
    #: Plain sentence when the link could not be followed; rows are then empty.
    error: str | None = None


class RelatedOut(BaseModel):
    groups: list[RelatedGroupOut] = Field(default_factory=list)


class CommentCreate(BaseModel):
    """What someone typed beside a record."""

    body: str = Field(min_length=1, max_length=COMMENT_MAX_LENGTH)


class CommentOut(BaseModel):
    """One note on a record. `by` is who wrote it; `mine` is whether the caller
    may delete it — computed server-side so the browser never guesses."""

    id: str
    body: str
    at: datetime
    by: str | None
    mine: bool


class CommentsOut(BaseModel):
    comments: list[CommentOut] = Field(default_factory=list)


class SectionViewOut(BaseModel):
    id: str
    name: str
    icon: str | None
    position: int
    #: What backs it: `workflow` | `connector` | `agent`. A COLUMN on the
    #: sections table, never a section break — grouping by kind would file two
    #: halves of the same job under different headings.
    kind: str = "workflow"
    #: pending | ready | failed — a section exists before its design does.
    design_status: str
    design_error: str | None = None
    #: The authored render spec. Empty until design completes.
    spec: dict[str, Any] = Field(default_factory=dict)
    #: True when a republish changed the workflow and the screen was rebuilt to
    #: match — it may not say what was agreed to, so it says so until seen.
    needs_review: bool = False
    #: False when the backing workflow is unpublished — history stays readable
    #: but the action is refused (FAILURE_MODES A3).
    is_live: bool = True
    dormant_reason: str | None = None
    rows: list[AppRecordOut] = Field(default_factory=list)
    total_rows: int = 0
    attention_rows: int = 0
    next_run_at: datetime | None = None
    #: False when nothing starts this section on its own (no schedule, no
    #: poller, no webhook) — so the screen must offer the action itself
    #: ("Add candidate", "Record count"). True when rows arrive by themselves
    #: and a manual button would only invite duplicate work.
    is_automatic: bool = False
    #: Lens-named stage distribution ("12 at Interview"). SQL GROUP BY, so a
    #: section with 40,000 runs costs what one with 40 costs.
    stage_tiles: list[StageTileOut] = Field(default_factory=list)
    #: Continue the embedded first page via GET .../sections/{id}/rows —
    #: pagination re-reads ONE section's rows, never the whole view.
    next_cursor: str | None = None


class AppTileOut(BaseModel):
    """One figure the app leads with.

    Four of these sit at the top of Overview. What they say is DERIVED, not
    authored — the app.v1 grammar has an app-level tiles field, but nothing
    authors it yet, so these are the four structural facts every app has:
    how much it holds, what needs a person, what it did today, what broke.

    `tone` is semantic. The renderer decides what "urgent" looks like; a spec
    could never name a colour and this does not either.
    """

    model_config = ConfigDict(extra="forbid")

    #: Stable key, so the renderer can pick an icon without matching on label.
    id: str
    label: str
    #: Already formatted — "₹9,88,400", "12", "—". A figure a person acts on is
    #: computed and formatted server-side, never assembled in a template.
    value: str
    #: The number behind `value`, for the count-up animation. None when the
    #: value is not a plain count (a currency string, an em dash).
    count: int | None = None
    #: `plain` | `urgent` | `positive`
    tone: str = "plain"
    #: One short line under the figure — "2 bills", "all good". Omitted rather
    #: than padded: an always-on strip leaves an empty band under every card.
    note: str | None = None


class TrendPointOut(BaseModel):
    """One day of the app's trend. Every day in the window is present,
    including the empty ones — a chart that hides its zeroes describes a
    different week on a quiet one."""

    model_config = ConfigDict(extra="forbid")

    day: date
    runs: int = 0
    failed: int = 0


class AppViewOut(BaseModel):
    """The complete server-rendered app payload."""

    id: str
    slug: str
    name: str
    description: str | None
    icon: str | None
    accent: str | None
    status: AppStatus
    #: App-level chrome spec (identity, tiles). Section specs live per section.
    spec: dict[str, Any] = Field(default_factory=dict)
    #: The caller's account role (owner/admin/member) — display only.
    role: str
    #: Computed from account permissions, so the renderer never re-derives them.
    can_run: bool = True
    can_manage: bool = False
    sections: list[SectionViewOut] = Field(default_factory=list)
    #: The four figures Overview leads with.
    tiles: list[AppTileOut] = Field(default_factory=list)
    #: What this app did, per day, oldest first. Empty when it has never run.
    trend: list[TrendPointOut] = Field(default_factory=list)


class AppOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    description: str | None
    icon: str | None
    accent: str | None
    status: AppStatus
    pinned: bool = False


class AppVersionOut(BaseModel):
    """One recorded composition. `manifest` is deliberately not typed field by
    field — it is a record of what the shapes WERE, and pinning it to today's
    schema would rewrite history every time the schema moved."""

    model_config = ConfigDict(from_attributes=True)

    version: int
    reason: str
    created_at: datetime
    created_by: str | None
    manifest: dict[str, Any]


class AppRestoreOut(BaseModel):
    version: int
    #: Parts whose workflow has moved on since this version was recorded. The
    #: restore puts the screens back; it deliberately does not rewind a running
    #: automation, so these are named rather than silently changed.
    workflows_moved_on: list[str] = Field(default_factory=list)


class RunAcceptedOut(BaseModel):
    section_id: str
    workflow_id: str
    idempotency_key: str


class ActionRequest(BaseModel):
    """One press from the frame (§4.4). `params` are already resolved from the
    row, the page state and the ask dialog; `record` is the row it was pressed
    on; `idempotency_key` guards a double press."""

    section_id: str | None = None
    action: str
    params: dict[str, Any] = Field(default_factory=dict)
    record: str | None = None
    #: The rows picked in a `select: true` table; the verb runs on each of them.
    #: None means an ordinary press on one record; `[]` means nothing was picked.
    records: list[str] | None = None
    idempotency_key: str


class ActionResultOut(BaseModel):
    """What happened to one row of a press on many."""

    record: str
    ok: bool
    message: str
    run_id: str | None = None


class ActionOut(BaseModel):
    """The receipt. A refusal is `ok: false` with a sentence, not a status code."""

    ok: bool
    message: str
    #: The accepted run's handle. A run row is created asynchronously, so this
    #: is the idempotency key the platform hands out at 202 everywhere else.
    run_id: str | None = None
    record: AppRecordOut | None = None
    #: One entry per picked row; empty for a press on a single record.
    results: list[ActionResultOut] = Field(default_factory=list)
