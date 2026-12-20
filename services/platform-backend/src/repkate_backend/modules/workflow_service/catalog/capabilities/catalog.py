"""Path helpers for the materialized-path catalog (key = the ``ref``). The catalog is flat rows keyed by ``ref`` (a ``:``-delimited path). To reason about"""

from __future__ import annotations


def depth(ref: str) -> int:
    """Nesting depth = number of path segments."""
    return len(ref.split(":"))


def ancestors_and_self(ref: str) -> list[str]:
    """Every ancestor path including self, root → self.

    ``"connector_ref:whatsapp:dashboard:read_message"`` →
    ``["connector_ref", "connector_ref:whatsapp",
       "connector_ref:whatsapp:dashboard",
       "connector_ref:whatsapp:dashboard:read_message"]``

    Implemented by unwinding the segment stack — no parent_ref column needed.
    """
    segments = ref.split(":")
    return [":".join(segments[: i + 1]) for i in range(len(segments))]


def parent_ref(ref: str) -> str | None:
    """The immediate parent path (ref minus its last segment), or None at the root."""
    head, sep, _ = ref.rpartition(":")
    return head if sep else None
