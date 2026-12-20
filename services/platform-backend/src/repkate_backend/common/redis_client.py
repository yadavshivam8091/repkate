"""Shared Redis/Valkey async client factory. The ONE place that constructs ``redis.asyncio`` clients, so adapters never call"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import redis.asyncio as redis

#: redis-py URL schemes (Valkey speaks the redis protocol, so it uses these too).
_VALID_SCHEMES = ("redis://", "rediss://", "unix://")


def create_redis_client(
    url: str,
    *,
    decode_responses: bool = True,
    max_connections: int = 20,
) -> redis.Redis:
    """Build a pooled ``redis.asyncio.Redis`` for ``url`` (a Settings value).

    Raises ``ValueError`` on a missing/malformed URL rather than silently falling
    back to localhost — a bad connection string should fail loud at construction,
    not connect somewhere unexpected.
    """
    if not url or not url.startswith(_VALID_SCHEMES):
        raise ValueError(
            f"Invalid Redis URL {url!r}: expected one of "
            f"{', '.join(_VALID_SCHEMES)} (set the URL in Settings, no default)."
        )

    import redis.asyncio as redis

    pool = redis.ConnectionPool.from_url(
        url,
        max_connections=max_connections,
        decode_responses=decode_responses,
    )
    return redis.Redis(connection_pool=pool)
