"""Composition root for truly-shared singletons. This module builds only the things shared across modules — the database session"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory
from repkate_backend.shared.messaging.adapters import build_queue

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.shared.messaging.ports import QueuePort


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide async SQLAlchemy session factory."""
    engine = create_engine(get_settings())
    return create_session_factory(engine)


@lru_cache
def get_queue() -> QueuePort:
    """Return the process-wide queue adapter chosen by ``QUEUE_BACKEND``."""
    return build_queue(get_settings())
