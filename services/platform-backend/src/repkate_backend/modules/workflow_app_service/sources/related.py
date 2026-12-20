"""`related`: the rows of another section that belong to one record of this one.

A record has a key, so a link is an exact lookup: the other section declares
which of ITS OWN columns holds this section's key, and this filters on that
column. No name matching, nothing derived in the browser.

The one complication is a property of the STORE: a key that is a position
rather than an identity shifts when rows move, so a row holding it would come
to point at a different record. Such a link is refused in plain words rather
than answered wrongly.
"""

from __future__ import annotations

from ..schemas import AppRecordOut
from ..spec.grammar.facts import Relation
from .predicates import value_of


def link_refusal(relation: Relation, *, owner_entity: str, key_stable: bool) -> str | None:
    """Why this link cannot be followed, in words a person reads."""
    if relation.key is None and not key_stable:
        return (
            f"This list doesn't keep a lasting id for each {owner_entity.lower()}, "
            f"so nothing can be tied to one yet."
        )
    return None


def related(
    rows: list[AppRecordOut], record: AppRecordOut, relation: Relation
) -> list[AppRecordOut]:
    """`rows` are the other section's; `record` is the one that was opened."""
    wanted = _norm(record.ref if relation.key is None else value_of(record, relation.key))
    if wanted is None:
        return []
    return [row for row in rows if _norm(value_of(row, relation.field)) == wanted]


def _norm(value: object) -> str | None:
    text = str(value).strip().casefold() if value is not None else ""
    return text or None
