"""Dev database reset — DROP the entire schema (all tables, types, alembic history).

DESTRUCTIVE. Local/dev only. Recreates an empty ``public`` schema so the migration
baseline can be regenerated/applied cleanly:

    python -m scripts.reset_db          # then: alembic upgrade head

Refuses to run against a non-local host unless REPKATE_ALLOW_DB_RESET=1 is set,
so it can't accidentally wipe a remote database.
"""

from __future__ import annotations

import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from repkate_backend.core.config import get_settings


def _assert_safe(url: str) -> None:
    is_local = "@localhost" in url or "@127.0.0.1" in url or "@/" in url
    if not is_local and os.getenv("REPKATE_ALLOW_DB_RESET") != "1":
        raise SystemExit(
            f"Refusing to reset a non-local database: {url.rsplit('@', 1)[-1]}\n"
            "Set REPKATE_ALLOW_DB_RESET=1 to override."
        )


async def reset() -> None:
    url = get_settings().database_url
    _assert_safe(url)
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
    finally:
        await engine.dispose()
    print(f"reset 'public' schema on {url.rsplit('@', 1)[-1]}")


if __name__ == "__main__":
    asyncio.run(reset())
