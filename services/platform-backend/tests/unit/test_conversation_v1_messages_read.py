"""Chat-open read path: newest messages first, paging backward, cards intact.

Opening a chat must show the END of the conversation, and the persisted
interaction cards must survive the JSON round trip with their status
(``pending``/``superseded``) — that status is what the FE renders on load, since
progress is deliberately never persisted.

Targets ``services/paging.py`` directly rather than ``ConversationService``:
importing the service pulls in v1's ORM models, which collide with v0's on
``conversation_session`` and break collection for the whole suite.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.conversation_service_v1.services.paging import page_backward

BASE = datetime(2026, 7, 25, 12, 0, tzinfo=UTC)


def _msg(n: int, *, parts: list[dict[str, Any]] | None = None) -> Any:
    """A stored Message row, n minutes after BASE (higher n = newer)."""
    return SimpleNamespace(
        id=f"msg_{n:03d}",
        created_at=BASE + timedelta(minutes=n),
        parts_json=parts if parts is not None else [{"type": "text", "text": f"m{n}"}],
    )


def _newest(rows: list[Any], limit: int, cursor: str | None = None) -> list[Any]:
    """What the repository query returns: newest `limit` rows (older than
    `cursor` when given), handed back oldest-first."""
    ordered = sorted(rows, key=lambda r: (r.created_at, r.id))
    if cursor:
        cutoff = datetime.fromisoformat(cursor)
        ordered = [r for r in ordered if r.created_at < cutoff]
    return ordered[-limit:] if limit < len(ordered) else ordered


def _texts(rows: list[Any]) -> list[str]:
    return [p["text"] for r in rows for p in r.parts_json]


def test_open_loads_the_newest_messages_oldest_first() -> None:
    """A long session must open on its END, not its beginning."""
    all_rows = [_msg(n) for n in range(1, 21)]  # m1 (oldest) .. m20 (newest)

    page_rows, next_cursor = page_backward(_newest(all_rows, 5 + 1), 5)

    assert _texts(page_rows) == ["m16", "m17", "m18", "m19", "m20"]
    assert next_cursor is not None, "older messages exist -> cursor to fetch them"


def test_next_cursor_pages_backward_without_gaps_or_overlap() -> None:
    all_rows = [_msg(n) for n in range(1, 21)]

    first, cursor = page_backward(_newest(all_rows, 6), 5)
    older, _ = page_backward(_newest(all_rows, 6, cursor), 5)

    assert _texts(first) == ["m16", "m17", "m18", "m19", "m20"]
    assert _texts(older) == ["m11", "m12", "m13", "m14", "m15"], "the 5 immediately before"
    assert not {r.id for r in older} & {r.id for r in first}, "no message rendered twice"


def test_no_cursor_when_the_whole_history_fits() -> None:
    all_rows = [_msg(n) for n in range(1, 4)]

    page_rows, next_cursor = page_backward(_newest(all_rows, 51), 50)

    assert _texts(page_rows) == ["m1", "m2", "m3"]
    assert next_cursor is None, "nothing older -> the FE must stop paging"


def test_empty_history_is_not_an_error() -> None:
    page_rows, next_cursor = page_backward([], 50)
    assert page_rows == []
    assert next_cursor is None


def test_interaction_cards_survive_with_their_status() -> None:
    """What the FE renders on load: the card plus whether it's still actionable.
    Progress is never persisted, so it must never appear here."""
    superseded = _msg(1, parts=[{
        "type": "interaction",
        "interaction": {"interaction_id": "gate_1", "kind": "clarification",
                        "items": [{"key": "channel", "question": "Which channel?"}]},
        "status": "superseded",
        "response_text": "Superseded by a newer request",
    }])
    pending = _msg(2, parts=[{
        "type": "interaction",
        "interaction": {"interaction_id": "gate_2", "kind": "clarification",
                        "items": [{"key": "threshold", "question": "What threshold?"}]},
        "status": "pending",
    }])

    page_rows, _ = page_backward(_newest([superseded, pending], 51), 50)

    cards = [p for r in page_rows for p in r.parts_json if p["type"] == "interaction"]
    assert [c["status"] for c in cards] == ["superseded", "pending"]
    assert cards[1]["interaction"]["items"][0]["question"] == "What threshold?"
    # the still-actionable card is the NEWEST one — that's the one the FE re-renders live
    assert page_rows[-1].parts_json[0]["status"] == "pending"
    assert not any(p["type"] == "progress" for r in page_rows for p in r.parts_json)
