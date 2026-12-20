"""Assign `capability_class` to every catalog action — the flat class the UI
renders a step with.

Three layers, applied in order so the most trustworthy source wins last:

1. **Category** — everything we own. An `agent.*` action IS the agent view.
2. **Derived rules** — an ordered table matched against the action name and its
   INPUT FIELD NAMES. Field names are the stronger signal (a "send" that takes
   `to` + `subject` is email whatever it is called), so field-shape rules are
   listed before name-only ones. Adding a class is one row in `RULES`.
3. **Hand-written** — the featured actions, where a wrong class is most visible.

Deterministic on purpose: an LLM pass over 7.6k actions costs real money, can't
be re-run cheaply, and is harder to audit than a rules table whose output you
can diff. Anything no rule claims falls to `general` — a plain form, stated
explicitly rather than left NULL, so the UI never has to treat
"unclassified" and "generic" as two different states.

Idempotent — re-running rewrites the same values.

Usage:
    uv run python scripts/seed_capability_classes.py --dry-run   # distribution only
    uv run python scripts/seed_capability_classes.py             # write
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory
from repkate_backend.modules.workflow_service.catalog.models import CapabilityProviderAction

# ── Layer 1: whole categories we own ────────────────────────────────────────

CATEGORY_CLASSES: dict[str, str] = {
    "agent": "agent",
    "logic": "logic",
    "human": "approval",
    "transform": "transform",
    "browser": "browser",
}


# ── Layer 2: derived rules ──────────────────────────────────────────────────


@dataclass(frozen=True)
class ClassRule:
    """One row of the rules table.

    `fields_all` is a list of GROUPS; the rule matches only when every group has
    at least one of its names among the action's input fields. That is what
    expresses "a destination AND some content" — the shape that actually
    distinguishes a message from any other write.
    """

    capability_class: str
    #: Substrings; any one appearing in the action name satisfies this part.
    action_any: tuple[str, ...] = ()
    fields_all: tuple[tuple[str, ...], ...] = field(default_factory=tuple)

    def matches(self, action: str, fields: set[str]) -> bool:
        if self.action_any and not any(token in action for token in self.action_any):
            return False
        if not self.action_any and not self.fields_all:
            return False
        return all(
            any(_has_field(fields, name) for name in group) for group in self.fields_all
        )


def _has_field(fields: set[str], name: str) -> bool:
    """Exact, or the field is `name_<something>`.

    Deliberately NOT a substring test: `"message" in "scheduled_message_id"` is
    true, which classed Slack's delete-a-scheduled-message as a compose. And a
    plain prefix test is no better — `"to"` would match `"topic"`.
    """
    return any(f == name or f.startswith(f"{name}_") for f in fields)


_RECIPIENT = ("to", "receiver", "recipient", "email_address")
_SUBJECT = ("subject",)
_DESTINATION = (
    "channel", "chat_id", "conversation", "room", "group_id",
    "phone", "number", "thread", "user_id",
)
_CONTENT = ("text", "message", "body", "content")
_ROWS = ("values", "rows", "row_data", "records")
_SHEET = ("worksheet", "sheet", "spreadsheet", "workbook", "table_id", "base_id", "database_id")

#: ORDER MATTERS — first match wins.
#:
#: READS ARE SETTLED FIRST, before any field-shape rule. A search action carries
#: the same field names as the write it searches over — Gmail's search takes
#: `subject`, Airtable's list takes `table_id` — so shape-matching them first
#: classed `gmail_search_mail` as an email compose and `list_records` as a table
#: write. What an action DOES beats what its inputs look like.
RULES: tuple[ClassRule, ...] = (
    # Unambiguous escape hatch.
    ClassRule("http", action_any=("custom_api_call", "http_request", "raw_request", "api_call")),
    # Reads — first, for the reason above.
    ClassRule("read", action_any=(
        "get_", "list_", "search", "find_", "fetch", "retrieve", "lookup",
        "query", "export", "read_", "download", "count_", "check_",
    )),
    # Ask-a-human shapes, before compose: these send a message but the STEP is
    # the waiting, which is a different card entirely.
    ClassRule("approval", action_any=("request_approval", "request_action", "wait_for")),
    # Destructive verbs, before compose: deleting a message is a record edit,
    # not a compose, however message-shaped its inputs look.
    ClassRule("record", action_any=("delete_", "remove_", "archive_", "cancel_", "close_")),
    # Compose: a recipient/destination plus something to say.
    ClassRule("email", fields_all=(_RECIPIENT, _SUBJECT)),
    ClassRule("email", action_any=("send_email", "send_mail", "reply_to_email", "draft")),
    ClassRule("message", fields_all=(_DESTINATION, _CONTENT)),
    ClassRule("message", action_any=(
        "send_message", "post_message", "send_direct", "send_channel", "send_sms",
    )),
    # Table writes: rows plus a sheet/table to put them in.
    ClassRule("table", fields_all=(_ROWS, _SHEET)),
    ClassRule("table", action_any=(
        "append_row", "append_multiple_rows", "insert_row", "update_row",
        "batch_create_rows", "batch_update_rows", "add_row", "upsert_record",
    )),
    ClassRule("file", action_any=("upload_file", "upload_attachment", "add_attachment")),
    ClassRule("record", action_any=(
        "create_", "add_", "update_", "upsert", "edit_", "set_", "delete_",
        "remove_", "archive", "move_", "cancel_", "close_", "send_", "post_",
        "invite", "assign", "share", "publish", "start_", "stop_", "run_",
        "mark_", "tag_", "subscribe", "enable", "disable", "generate",
    )),
)

#: Near-last resort, from the catalog's own safety block: a write is a record
#: edit, a read is a read. Complete coverage without inventing a verb list long
#: enough to cover 7,600 actions.
_EFFECT_CLASS = {"write": "record", "read": "read"}

#: Final fallback — an honest "plain form, nothing special about this one".
#: Preferred over NULL so every action carries a class and the UI never has to
#: treat "unclassified" and "generic" as two different states.
GENERAL = "general"


def derive(
    action: str,
    action_type: str,
    input_schema: dict[str, Any] | None,
    safety: dict[str, Any] | None,
) -> str:
    """The class this action earns from its name, input shape, then its effect."""
    if action_type == "trigger":
        # A trigger's view is the picker plus its own inputs — distinct from any
        # step, and already knowable without inspecting anything else.
        return "trigger"
    fields = {
        str(name).lower() for name in ((input_schema or {}).get("properties") or {})
    }
    normalized = action.lower().replace("-", "_")
    for rule in RULES:
        if rule.matches(normalized, fields):
            return rule.capability_class
    return _EFFECT_CLASS.get(str((safety or {}).get("effect") or ""), GENERAL)


# ── Layer 3: hand-written, wins over everything ─────────────────────────────

ACTION_CLASSES: dict[str, str] = {
    "connector.slack.send_message": "message",
    "connector.slack.send_channel_message": "message",
    "connector.slack.send_direct_message": "message",
    "connector.slack.slack_post_message": "message",
    "connector.slack.slack_send_direct_message": "message",
    "connector.slack.slack_send_ephemeral_message": "message",
    "connector.whatsapp.send_message": "message",
    "connector.whatsapp.send_media": "message",
    "connector.whatsapp.send-template-message": "message",
    "connector.gmail.send_email": "email",
    "connector.gmail.reply_to_email": "email",
    "connector.gmail.create_draft_reply": "email",
    "connector.microsoft_excel_365.append_multiple_rows": "table",
    "connector.microsoft_excel_365.append_row": "table",
    "connector.microsoft_excel_365.update_row": "table",
    "connector.google_sheets.insert_row": "table",
    "connector.google_sheets.update_row": "table",
}


async def main(*, dry_run: bool) -> None:
    engine = create_engine(get_settings())
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session, session.begin():
            rows = (await session.scalars(select(CapabilityProviderAction))).all()
            counts: Counter[str] = Counter()
            samples: dict[str, list[str]] = {}

            for row in rows:
                if row.category in CATEGORY_CLASSES:
                    assigned = CATEGORY_CLASSES[row.category]
                else:
                    assigned = derive(row.action or "", row.type, row.input_schema, row.safety)
                assigned = ACTION_CLASSES.get(row.capability_ref, assigned)

                counts[assigned or "(none)"] += 1
                samples.setdefault(assigned or "(none)", []).append(row.capability_ref)
                if not dry_run:
                    row.capability_class = assigned

            if dry_run:
                session.expunge_all()

        total = sum(counts.values())
        print(f"{'DRY RUN — ' if dry_run else ''}{total} actions\n")
        for name, n in counts.most_common():
            print(f"  {name:<12} {n:>5}   e.g. " + ", ".join(samples[name][:3]))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Assign capability_class to catalog actions")
    parser.add_argument(
        "--dry-run", action="store_true", help="report the distribution, write nothing"
    )
    args = parser.parse_args()
    asyncio.run(main(dry_run=args.dry_run))
