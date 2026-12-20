"""Backward (newest-first) keyset paging — the shape chat history needs.

Its own module, free of any ORM import, so it can be unit-tested directly:
importing ``conversation_service`` would pull in this module's ORM models, which
collide with v0's on ``conversation_session`` when both land in one process.
"""

from __future__ import annotations

from typing import Any, Protocol


class _HasCreatedAt(Protocol):
    created_at: Any


def page_backward(rows: list[Any], limit: int) -> tuple[list[Any], str | None]:
    """Trim an oldest-first window of ``limit + 1`` rows into one page.

    Chat pages BACKWARD: a session opens on the END of the conversation and
    scrolls up into older messages. Callers fetch the NEWEST ``limit + 1`` rows
    (oldest-first); the extra row, if present, is the oldest one and only proves
    that more history exists — so it is dropped from the FRONT and the cursor
    points at the oldest row actually kept.

    Returns ``(page_rows, next_cursor)``; ``next_cursor`` is None when the whole
    history is already loaded, so the FE knows to stop paging.
    """
    has_more = len(rows) > limit
    page_rows = rows[-limit:] if has_more else rows
    next_cursor = page_rows[0].created_at.isoformat() if has_more and page_rows else None
    return page_rows, next_cursor
