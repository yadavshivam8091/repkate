"""Postgres persistence for connection status and one-time OAuth CSRF state."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseRepository

from .model import ConnectorConnection, OAuthConnectionState


class ConnectionRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def save_state(
        self, account_id: str, connector: str, state_hash: str, expires_at: datetime
    ) -> None:
        async with self._session_factory() as session, session.begin():
            await session.execute(
                delete(OAuthConnectionState).where(
                    OAuthConnectionState.expires_at < datetime.now(UTC)
                )
            )
            session.add(
                OAuthConnectionState(
                    id=new_id("oauth_state"),
                    account_id=account_id,
                    connector=connector,
                    state_hash=state_hash,
                    expires_at=expires_at,
                )
            )

    async def consume_state(self, account_id: str, connector: str, state_hash: str) -> bool:
        async with self._session_factory() as session, session.begin():
            row = await session.scalar(
                select(OAuthConnectionState).where(
                    OAuthConnectionState.account_id == account_id,
                    OAuthConnectionState.connector == connector,
                    OAuthConnectionState.state_hash == state_hash,
                    OAuthConnectionState.expires_at >= datetime.now(UTC),
                )
            )
            if row is None:
                return False
            await session.delete(row)
            return True

    async def upsert_connection(self, **values: Any) -> dict[str, Any]:
        values = {**values, "id": new_id("connection")}
        async with self._session_factory() as session, session.begin():
            stmt = insert(ConnectorConnection).values(**values)
            update_values = {
                key: value
                for key, value in values.items()
                if key not in {"id", "account_id", "connector"}
            }
            await session.execute(
                stmt.on_conflict_do_update(constraint="uq_connector_connection", set_=update_values)
            )
            row = await session.scalar(
                select(ConnectorConnection).where(
                    ConnectorConnection.account_id == values["account_id"],
                    ConnectorConnection.connector == values["connector"],
                )
            )
            assert row is not None
            return _as_dict(row)

    async def get_connection(self, account_id: str, connector: str) -> dict[str, Any] | None:
        async with self._session_factory() as session:
            row = await session.scalar(
                select(ConnectorConnection).where(
                    ConnectorConnection.account_id == account_id,
                    ConnectorConnection.connector == connector,
                )
            )
            return _as_dict(row) if row is not None else None

    async def connected_by_connector(self, account_id: str) -> dict[str, str]:
        """connector -> connection id, for the connectors this account has live.

        Feeds plan compilation: the plan carries an opaque connection id per op,
        never a credential. Only ``connected`` rows qualify — a disconnected one
        would produce a plan that fails at the first provider call.
        """
        async with self._session_factory() as session:
            rows = await session.scalars(
                select(ConnectorConnection).where(
                    ConnectorConnection.account_id == account_id,
                    ConnectorConnection.status == "connected",
                )
            )
            return {row.connector: row.id for row in rows}

    async def get_connected_by_id(self, connection_id: str) -> dict[str, Any] | None:
        """The connection an executor names in its plan.

        Matched on ``id``, which is what ``connected_by_connector`` puts in the
        plan — never ``credential_id``, the vault reference that must not travel.
        """
        async with self._session_factory() as session:
            row = await session.scalar(
                select(ConnectorConnection).where(
                    ConnectorConnection.id == connection_id,
                    ConnectorConnection.status == "connected",
                )
            )
            return _as_dict(row) if row is not None else None


def _as_dict(row: ConnectorConnection) -> dict[str, Any]:
    return {
        "account_id": row.account_id,
        "connector": row.connector,
        "provider": row.provider,
        "status": row.status,
        "credential_id": row.credential_id,
        "validated": row.validated,
        "validation_reason": row.validation_reason,
    }
