"""``activity_event`` — one log of everything a person or a job did.

It replaces `account_audit_event` (same shape, one writer, zero rows) and sits
beside `run_activity_event`, which stays: that table is a REPLAYABLE per-step
stream read by the live run view, thousands of rows per run. A run contributes
two or three rows here — started, finished, an approval — and its frames stay
where they belong. Otherwise one busy schedule buries every human action in the
account.

Three things are deliberately denormalised, and each one buys a read:

  · `subject_label` and `summary` are frozen at write time, so renaming a
    section later cannot rewrite its own history, and rendering a feed never
    needs a join — least of all into encrypted user names.
  · `app_id` / `workflow_id` / `run_id` are carried on every row that belongs
    to one, so "this app's activity" is a single index scan rather than a walk
    through its sections.
  · `actor_user_id` stays an ID. Names live behind PII encryption in
    `user_service`, and every surface resolves it to "you" or "a teammate"
    anyway. `actor_label` is only for non-humans: Scheduler, Publish worker.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin

# ─── What belongs in here ────────────────────────────────────────────────────
#
# A DECISION SOMEONE MADE. Nothing else.
#
# The test is: would a person, reading this feed next month, be surprised it is
# there? A teammate installing an app, switching one on, removing a part,
# approving something, connecting an account — yes. A schedule firing for the
# nine-hundredth time — no.
#
# In particular:
#
#   · runs started BY A PERSON are recorded; runs started by a schedule or a
#     trigger are NOT. Every run of either kind is already a row in the run
#     tables, with its own status, timing and steps — a second copy here would
#     bury the human actions this feed exists for, and answer no question the
#     runs list does not already answer better.
#   · a section re-designed after a publish is NOT recorded here: it produces a
#     version, and the version history is where "what did it look like" lives.
#   · nothing writes a row for reading, opening, filtering or navigating.
#
#: Verb and subject, not one dotted event name: `("added_section", "app")`
#: filters and groups, where `"app.section.added.v2"` becomes a parsing problem
#: the first time someone asks "everything that touched this app".
ACTIONS = (
    "created",
    "updated",
    "renamed",
    "archived",
    "deleted",
    "restored",
    "added_section",
    "removed_section",
    "configured",
    "published",
    "unpublished",
    "switched_on",
    "installed",
    "listed",
    "unlisted",
    "connected",
    "disconnected",
    "approved",
    "declined",
    "run_started",
    "run_finished",
    "run_failed",
    "invited",
    "role_changed",
    "removed_member",
)

SUBJECTS = (
    "app",
    "section",
    "workflow",
    "run",
    "connection",
    "template",
    "member",
    "account",
)


class ActivityEvent(Base, IdMixin):
    """Append-only. No `updated_at`, no `updated_by`: an event that could be
    edited would not be a record of anything."""

    __tablename__ = "activity_event"
    __table_args__ = (
        Index("ix_activity_event_account", "account_id", "created_at"),
        Index("ix_activity_event_app", "app_id", "created_at"),
        Index("ix_activity_event_workflow", "workflow_id", "created_at"),
        Index("ix_activity_event_subject", "subject_type", "subject_id", "created_at"),
    )

    account_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)

    #: user | system | agent
    actor_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    actor_user_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    #: Only for non-humans — "Scheduler", "Publish worker". Never a person.
    actor_label: Mapped[str | None] = mapped_column(String(80), nullable=True)

    action: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(24), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(ID_MAX_LENGTH), nullable=False)
    subject_label: Mapped[str | None] = mapped_column(String(200), nullable=True)

    #: Where it belongs. Nullable and indexed — this is what makes a surface's
    #: feed one scan.
    app_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    workflow_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)

    #: The sentence, written once. Feeds render this; they do not compose it.
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    #: Ties a burst to one API call — "switched on" writes five rows and the
    #: feed collapses them into one line.
    request_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
