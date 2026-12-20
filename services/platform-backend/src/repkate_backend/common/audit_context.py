"""Ambient audit actor — a contextvars.ContextVar carrying the actor for the unit
of work in flight. Populated at HTTP/auth boundaries; read by SQLAlchemy before_flush."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token

#: Prefix marking a non-human (automated) actor.
SYSTEM_PREFIX = "system:"

_actor: ContextVar[str | None] = ContextVar("audit_actor", default=None)


def get_actor() -> str | None:
    """Return the actor for the current context (or ``None`` if unset)."""
    return _actor.get()


def set_actor(actor: str | None) -> Token[str | None]:
    """Set the current actor for the rest of this task."""
    return _actor.set(actor)


def system_actor(name: str) -> str:
    """Build a system actor sentinel, e.g. ``system_actor("scheduler")``."""
    return f"{SYSTEM_PREFIX}{name}"


@contextmanager
def actor_scope(actor: str | None) -> Iterator[None]:
    """Bind ``actor`` for the duration of the ``with`` block, then restore it."""
    token = _actor.set(actor)
    try:
        yield
    finally:
        _actor.reset(token)
