"""GenericRepository — standard tenant-scoped CRUD. Subclass it and add only custom
queries; the ~70% identical boilerplate stays in one place."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Generic, TypeVar

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.core.base import BaseRepository

M = TypeVar("M")


def _parse_cursor(cursor: str) -> datetime:
    value = datetime.fromisoformat(cursor)
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class GenericRepository(BaseRepository, Generic[M]):
    """Standard CRUD for ``model``'s own table. Subclass; add custom queries only."""

    #: The mapped model this repository owns. Subclasses MUST set it.
    model: type[M]
    #: Column used to scope reads/lists to a tenant. ``None`` = account-agnostic.
    account_column: str | None = "account_id"
    #: Column used for keyset pagination (newest-first).
    order_column: str = "created_at"

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)
        if not hasattr(type(self), "model"):
            raise TypeError(f"{type(self).__name__} must set a `model` class attribute")

    # -- reads ---------------------------------------------------------------
    async def get(self, id_: str) -> M | None:
        async with self._session_factory() as session:
            result = await session.execute(select(self.model).where(self.model.id == id_))
            return result.scalars().first()

    async def get_for_account(self, id_: str, account_id: str) -> M | None:
        """Get by id, but only if it belongs to ``account_id`` (tenant guard)."""
        row = await self.get(id_)
        if row is None or self.account_column is None:
            return row
        return row if getattr(row, self.account_column, None) == account_id else None

    async def list_for_account(
        self, account_id: str, *, limit: int = 50, cursor: str | None = None
    ) -> list[M]:
        """Newest-first, keyset-paginated on ``order_column``. Account-scoped when
        ``account_column`` is set."""
        order_col = getattr(self.model, self.order_column)
        async with self._session_factory() as session:
            stmt = select(self.model)
            if self.account_column is not None:
                stmt = stmt.where(getattr(self.model, self.account_column) == account_id)
            if cursor:
                stmt = stmt.where(order_col < _parse_cursor(cursor))
            stmt = stmt.order_by(order_col.desc()).limit(limit)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def count_for_account(self, account_id: str) -> int:
        async with self._session_factory() as session:
            stmt = select(func.count()).select_from(self.model)
            if self.account_column is not None:
                stmt = stmt.where(getattr(self.model, self.account_column) == account_id)
            return int((await session.execute(stmt)).scalar_one())

    # -- writes (commit-on-write, mirroring the bespoke repos) ---------------
    async def create(self, row: M) -> M:
        async with self._session_factory() as session:
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row

    async def update(self, id_: str, **fields: Any) -> M | None:
        async with self._session_factory() as session:
            result = await session.execute(select(self.model).where(self.model.id == id_))
            row = result.scalars().first()
            if row is None:
                return None
            for key, value in fields.items():
                setattr(row, key, value)
            await session.commit()
            await session.refresh(row)
            return row

    async def delete(self, id_: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(sa_delete(self.model).where(self.model.id == id_))
            await session.commit()
            return bool(result.rowcount)
