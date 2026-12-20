"""Pagination primitives shared across module APIs. A simple cursor/limit request and a generic page envelope. Generic over the"""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel

ItemT = TypeVar("ItemT")

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


class PageParams(BaseModel):
    """Inbound pagination parameters."""

    cursor: str | None = None
    limit: int = DEFAULT_LIMIT


class Page(BaseModel, Generic[ItemT]):
    """A page of results plus the cursor to fetch the next page."""

    items: list[ItemT]
    next_cursor: str | None = None
    #: Total matching rows, when the endpoint can afford the count. OPTIONAL on
    #: purpose: a keyset cursor cannot derive a total, so every caller that wants
    #: "showing 12 of 28" has to opt in with its own COUNT query. Endpoints that
    #: do not set it leave it None, and clients must treat None as "unknown"
    #: rather than zero.
    total: int | None = None
