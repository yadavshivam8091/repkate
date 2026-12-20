from __future__ import annotations

from typing import Any, cast

from repkate_backend.core.config import Settings
from repkate_backend.db.session import create_engine


def test_create_engine_uses_configured_pool_settings() -> None:
    engine = create_engine(
        Settings(
            database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
            db_pool_size=3,
            db_max_overflow=4,
            db_pool_timeout_sec=5,
            db_pool_recycle_sec=6,
        )
    )

    pool = cast(Any, engine.sync_engine.pool)
    assert pool.size() == 3
    assert pool._max_overflow == 4
    assert pool._timeout == 5
    assert pool._recycle == 6
