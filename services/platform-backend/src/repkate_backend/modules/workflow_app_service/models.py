"""Product App tables.

Five tables, three lifetimes — see `RUN_PROJECTION.md` (LOCKED 2026-08-15):

* **composition** (`product_app`, `_section`, `_source`) — what the user
  assembled. Relational, FK'd, queryable; `derive.py` reads FROM it. Each
  source carries the workflow VERSION the section was designed against.
* **transformer** (`product_app_transformer`) — ONE per section, the current
  lens over all its sources. Applied at READ time.
* **comments** (`product_app_comment`) — what the team said about a record.
  Ours, not the customer's store: a lead lives in their sheet, a note about it
  does not belong there.
* **run facts** (`product_app_run`) — the app's own copy of what each run did,
  written as the run advances, outliving the engine's 50-run retention. Facts
  only: nothing any lens produced (no subject, no stage) is ever a column here,
  because one run may be read by several sections through different lenses.

A row is one RUN, not one folded subject: new data is a new run is a new row,
and a run that resumes after an approval keeps growing its own row.

Specs live on the composition rows: the app spec on `product_app.spec`, each
section's on `product_app_section.spec`. Neither ever contains a workflow id,
step id, or binding path — that coupling belongs to the transformer alone.
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import AuditMixin, Base, IdMixin, TimestampMixin

from .constants import (
    COMMENT_MAX_LENGTH,
    AppStatus,
    DesignStatus,
    SectionArchetype,
    SourceKind,
    SpecSource,
)

#: Local alias — this module never imports a sibling module's types.
type JsonObject = dict[str, object]


def _values(enum_cls: type[enum.StrEnum]) -> list[str]:
    return [member.value for member in enum_cls]


class ProductApp(Base, IdMixin, TimestampMixin):
    """The container: a named product over N workflows, for one job."""

    __tablename__ = "product_app"
    __table_args__ = (
        UniqueConstraint("account_id", "slug", name="uq_product_app_account_slug"),
        Index("ix_product_app_account", "account_id"),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon: Mapped[str | None] = mapped_column(String(60), nullable=True)
    accent: Mapped[str | None] = mapped_column(String(40), nullable=True)
    #: Composition version — bumped when specs are re-derived, so a bad
    #: regeneration can be rolled back.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[AppStatus] = mapped_column(
        SAEnum(
            AppStatus,
            name="product_app_status_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_values,
        ),
        nullable=False,
        default=AppStatus.active,
        server_default=AppStatus.active.value,
    )
    #: App-level presentation: identity, nav, tiles. Workflow-agnostic.
    spec: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: Custom host once apps leave the shared subdomain. Null = default mount.
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    #: Listed in the gallery for every account. Still owned by the account that
    #: made it — platform bundles are simply the platform account's public apps.
    #: Installing COPIES, so a public app and its installs share nothing.
    is_public: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    #: Gallery filter. Same taxonomy as the workflow-template gallery.
    category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    #: The public app this was installed from. Provenance only — deliberately
    #: no FK, so deleting the original leaves the copy working and still says
    #: where it came from. Lets the gallery show "Installed" instead of "Install".
    installed_from: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: Promoted in the marketplace. A PLATFORM decision, not the publisher's:
    #: anyone could tick this on their own app, and then it would mean nothing.
    featured: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    #: In the team's sidebar. Per ACCOUNT, not per user: an app is a team
    #: surface, and a pin only its author could see would be the opposite of
    #: shipping it to them. Only a live app can be pinned — a draft in the nav
    #: is a dead link.
    pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )


class ProductAppVersion(Base, IdMixin, AuditMixin):
    """What the app was made of, at one moment.

    A MANIFEST, not a copy of the world: per part, the name and position, the
    spec and lens as they stood, and a pin to the workflow version behind it.

    Spec and transform are embedded rather than referenced because neither has
    a history of its own — a section's spec is overwritten in place and its
    transformer row is upserted, so a pointer would name a row whose contents
    had since changed. `workflow_version_id` IS a safe pointer: workflow
    versions are append-only.

    Append-only itself, hence `AuditMixin` rather than `TimestampMixin`: a
    version that could be edited would not be a version.
    """

    __tablename__ = "product_app_version"
    __table_args__ = (
        UniqueConstraint("app_id", "version", name="uq_product_app_version_app_version"),
        Index("ix_product_app_version_app", "app_id", "version"),
    )

    app_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("product_app.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    #: Why it exists, named after what changed rather than who clicked what:
    #: sections_changed · section_redesigned · workflow_promoted · activated.
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    manifest: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ProductAppSection(Base, IdMixin, TimestampMixin):
    """A named business capability. What the user sees — "Outreach", never
    "outreach_email_v3"."""

    __tablename__ = "product_app_section"
    __table_args__ = (Index("ix_product_app_section_app", "app_id", "position"),)

    app_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("product_app.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    icon: Mapped[str | None] = mapped_column(String(60), nullable=True)
    #: Derived, never chosen: a stable subject ⇒ tracker, otherwise utility.
    archetype: Mapped[SectionArchetype] = mapped_column(
        SAEnum(
            SectionArchetype,
            name="product_app_section_archetype_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_values,
        ),
        nullable=False,
        default=SectionArchetype.utility,
        server_default=SectionArchetype.utility.value,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Section rendering: columns, labels, action wording. No binding paths.
    spec: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: A section exists before its spec does — the worker fills it in.
    design_status: Mapped[DesignStatus] = mapped_column(
        SAEnum(
            DesignStatus,
            name="product_app_design_status_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_values,
        ),
        nullable=False,
        default=DesignStatus.pending,
        server_default=DesignStatus.pending.value,
    )
    design_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Set when a republish CHANGED the workflow and the spec was rebuilt to
    #: match. The screen may now say different things than the person who set it
    #: up agreed to, so it says so until someone looks (FAILURE_MODES A1).
    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )


class ProductAppSource(Base, IdMixin, TimestampMixin):
    """What backs a section. One section may have several — that is the merge
    mechanism, and the reason this is a table rather than a column."""

    __tablename__ = "product_app_source"
    __table_args__ = (
        UniqueConstraint("section_id", "workflow_id", name="uq_product_app_source_section_wf"),
        Index("ix_product_app_source_workflow", "workflow_id"),
    )

    section_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("product_app_section.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[SourceKind] = mapped_column(
        SAEnum(
            SourceKind,
            name="product_app_source_kind_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_values,
        ),
        nullable=False,
        default=SourceKind.workflow,
        server_default=SourceKind.workflow.value,
    )
    workflow_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("workflow.id", ondelete="CASCADE"),
        nullable=True,
    )
    #: Set when kind is `connector` or `agent`: the single capability this
    #: section is. Soft ref — capabilities are catalogue rows, versioned by the
    #: catalogue, not by us. The section's `workflow_id` still points at the
    #: one-step workflow that actually runs; this records what it was made FROM,
    #: so the screen can be derived from the capability's own schema.
    capability_ref: Mapped[str | None] = mapped_column(String(240), nullable=True)
    #: The workflow version this section is currently DESIGNED against. The pin
    #: lives here, not on the transformer, because it describes the feed.
    workflow_version_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), nullable=True
    )
    #: Hash of that version's document. A republish whose hash is unchanged
    #: just bumps the pin instead of paying for a model call to rewrite the
    #: same spec.
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ProductAppTransformer(Base, IdMixin, TimestampMixin):
    """The ONLY place workflow coupling lives — ONE lens per section.

    Per-section because two apps may present the same workflow differently.
    NOT per workflow version: all runs, whatever era produced them, are read
    through the section's one current lens. After a breaking republish an old
    run's rebound cells resolve to nothing — resolution is total, so a row
    degrades to a blank rather than a wrong value, and `needs_review` flags
    exactly that moment. The approved view is THE view, including of history.
    """

    __tablename__ = "product_app_transformer"
    __table_args__ = (
        UniqueConstraint("section_id", name="uq_product_app_transformer_section"),
    )

    section_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("product_app_section.id", ondelete="CASCADE"),
        nullable=False,
    )
    #: `{"out": {...}, "in": {...}}` — run facts→AppRecord and action→run inputs.
    transform: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    source: Mapped[SpecSource] = mapped_column(
        SAEnum(
            SpecSource,
            name="product_app_spec_source_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_values,
        ),
        nullable=False,
        default=SpecSource.derived,
        server_default=SpecSource.derived.value,
    )
    #: Grammar version, so a stored transform can be upcast on read.
    spec_version: Mapped[str] = mapped_column(
        String(20), nullable=False, default="1", server_default="1"
    )


class ProductAppRun(Base, IdMixin, TimestampMixin):
    """The app's own copy of what one run did. One row per run, forever.

    Exists because run retention purges at 50 and an app must not watch its
    history vanish — this table has no FK into any run table, so the engine's
    retention can never reach it.

    **Facts only.** Nothing a lens produced is a column here: no subject, no
    stage, no state. One workflow can feed sections in several apps, each
    binding different meaning to the same run, so a stored subject would be
    right for one section and wrong for every other. Everything lens-derived
    is computed at read from what IS here.

    Filled from BOTH delivery planes: live frames carry step status and timing
    as the run advances; the finish report carries the step OUTPUTS in one
    batch at the end. So a mid-flight row is live for its subject (inputs),
    stage and state, while output-bound fields fill in on completion.
    """

    __tablename__ = "product_app_run"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_product_app_run_run"),
        #: The section page: this workflow's runs, newest first.
        Index("ix_product_app_run_workflow_started", "workflow_id", "started_at"),
        #: Tiles: counts by status, no scan.
        Index("ix_product_app_run_workflow_status", "workflow_id", "status"),
        Index("ix_product_app_run_account", "account_id"),
    )

    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    workflow_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: The era that RAN — immutable, and what tells a reader which workflow
    #: version's step ids this row's keys belong to.
    workflow_version_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: The engine's run. A soft ref BY DESIGN — no FK, so retention cannot
    #: cascade a delete into the app's history.
    run_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    #: queued | running | waiting | completed | failed | cancelled.
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    #: Furthest step completed. A column, not a JSONB dig, so stage tiles are
    #: a GROUP BY rather than a scan.
    last_completed_step_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    #: The run's inputs — `{{$.inputs.x}}` resolves against this.
    inputs: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: step_id → that step's output summary. `{{$.steps.x.output.y}}` resolves
    #: against this. Merged in at finish (see the class docstring).
    outputs: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: step_id → `{"status": ..., "at": ...}`. Rich rather than a bare status
    #: so an expanded row can say WHEN each milestone happened.
    step_status: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ProductAppComment(Base, IdMixin, AuditMixin):
    """What the team said about one record — OURS, never the customer's store.

    A lead lives in their Google Sheet; a comment about it does not belong
    there, so it is kept here, keyed by (section, record key). `record_key` is
    opaque text we do not control (a sheet row number, an Airtable record id):
    never parsed, only matched.

    `created_by` is the account member who wrote it — the same audit identity
    every other row carries. There is no member table and never will be
    (DESIGN-LOCKED: account membership IS the access model).

    Append-only for everyone but the author, who may delete their own.
    """

    __tablename__ = "product_app_comment"
    __table_args__ = (
        #: The thread: one record's comments, oldest first.
        Index("ix_product_app_comment_record", "section_id", "record_key", "created_at"),
    )

    section_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("product_app_section.id", ondelete="CASCADE"),
        nullable=False,
    )
    record_key: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(String(COMMENT_MAX_LENGTH), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
