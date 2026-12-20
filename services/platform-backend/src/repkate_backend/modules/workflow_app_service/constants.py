"""Product App API surface and vocabulary.

Deliberately no app-specific role system: apps reuse account membership and the
platform's existing roles, so a user has one identity, one login, one settings
page. Viewing and running follow the same rule as the workflow pages (any
account member); managing an app follows account-admin.
"""

from __future__ import annotations

import enum
from typing import Final

API_PREFIX: Final = "/api/v1/apps"
API_TAG: Final = "apps"


class AppStatus(enum.StrEnum):
    #: Being built. It exists — so the work survives a closed tab, another
    #: device and the OAuth round trip a connection needs — but it is nobody
    #: else's business: drafts are excluded from the gallery and from
    #: "installed" provenance, and they cannot be switched on until they have
    #: something in them.
    draft = "draft"
    active = "active"
    archived = "archived"


class SectionArchetype(enum.StrEnum):
    """How a section renders — DERIVED, never chosen.

    `tracker` when the workflow has a stable subject (trigger payload field or
    required input); `utility` otherwise. A workflow with nothing to key on
    cannot fake a tracker, which is the correct answer rather than a table of
    meaningless rows.
    """

    tracker = "tracker"
    utility = "utility"


class SourceKind(enum.StrEnum):
    """What backs a section.

    `workflow` is the whole recipe. `connector` and `agent` are single
    capabilities — one action with its own inputs ("Look up a GSTIN", "Draft a
    reply"). Those still get a one-step workflow behind them, because nothing
    executes a lone capability; the kind records what the section IS, so the
    designer can derive its screen from the capability's schema rather than
    asking a model.
    """

    workflow = "workflow"
    agent = "agent"
    connector = "connector"


class SpecSource(enum.StrEnum):
    """How a spec/transformer was produced. `derived` is the deterministic
    floor; the others upgrade it without changing the shape."""

    derived = "derived"
    authored = "authored"
    template = "template"
    #: The plan itself, kept verbatim — a storage section's columns are agreed
    #: with the person and read from the store, so no model shapes them.
    planned = "planned"


#: DERIVED at read time from a run's status and step outcomes — never stored.
#: `RUN_PROJECTION.md`: running/waiting → pending · any failed step → attention
#: · completed clean → ok.
class RowState(enum.StrEnum):
    """A materialised row's state — business language, not run status."""

    ok = "ok"
    attention = "attention"
    pending = "pending"


#: Section design is queued so the app is usable immediately and one slow or
#: failing section never blocks the others.
DESIGN_STREAM: Final = "product_app.section.design"
DESIGN_GROUP: Final = "product-app-designer"


class DesignStatus(enum.StrEnum):
    #: Proposed in the builder and not yet built: the section exists so the
    #: person can SEE the app they are about to accept, drawn from a spec the
    #: plan supplied. Nothing feeds it until a part is attached.
    planned = "planned"
    pending = "pending"
    ready = "ready"
    #: The design worker tried and something went wrong — a bad authored spec,
    #: a stale frozen one. Shown with its reason and a retry.
    failed = "failed"
    #: Not an error: the section's workflow simply is not live yet, so there is
    #: nothing to design against. Found live (2026-08-15) sharing `failed` with
    #: real errors — a section a user has simply not published yet read
    #: identically to one that is actually broken.
    unpublished = "unpublished"


#: Rows shown per section on the app view.
SECTION_ROW_LIMIT: Final = 50
#: ponytail: sources scan at most this many store rows / newest runs; a section
#: past that gets approximate counts. Push the where[] into SQL/the store then.
SOURCE_SCAN_LIMIT: Final = 2000

#: Recent runs consulted when checking whether a section is busy.
SECTION_RUN_LIMIT: Final = 20

#: Grammar version stamped on derived specs and transformers.
SPEC_VERSION: Final = "1"

#: How many days the Overview trend covers. A fortnight: long enough for a
#: weekly rhythm to be visible, short enough that every point is a day a person
#: can still remember.
TREND_DAYS = 14

#: One comment's ceiling. A note beside a record, not a document.
COMMENT_MAX_LENGTH = 2000
#: How many comments one record's thread returns. Nobody scrolls past this.
COMMENT_PAGE_LIMIT = 200
