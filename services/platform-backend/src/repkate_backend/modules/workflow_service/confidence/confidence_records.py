"""Confidence record repository — upsert/get/query by (namespace, subject_key)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseRepository

from .confidence_record import ConfidenceRecord


class ConfidenceRecordRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def get(self, namespace: str, subject_key: str) -> ConfidenceRecord | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ConfidenceRecord).where(
                    ConfidenceRecord.namespace == namespace,
                    ConfidenceRecord.subject_key == subject_key,
                )
            )
            return result.scalar_one_or_none()

    async def get_many(
        self, namespace: str, subject_keys: list[str]
    ) -> dict[str, ConfidenceRecord]:
        """Batch fetch by subject_key — used to embed a confidence snapshot into a
        workflow at assembly/provision time (one query, not one per step)."""
        if not subject_keys:
            return {}
        async with self._session_factory() as session:
            result = await session.execute(
                select(ConfidenceRecord).where(
                    ConfidenceRecord.namespace == namespace,
                    ConfidenceRecord.subject_key.in_(subject_keys),
                )
            )
            return {row.subject_key: row for row in result.scalars().all()}

    async def upsert(
        self,
        *,
        namespace: str,
        subject_key: str,
        successes: float,
        failures: float,
        score: float,
        last_outcome: str | None,
        dimensions: dict[str, Any],
        account_id: str | None,
    ) -> ConfidenceRecord:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ConfidenceRecord).where(
                    ConfidenceRecord.namespace == namespace,
                    ConfidenceRecord.subject_key == subject_key,
                )
            )
            record = result.scalar_one_or_none()
            if record is None:
                record = ConfidenceRecord(
                    id=new_id("confidence_record"),
                    namespace=namespace,
                    subject_key=subject_key,
                    account_id=account_id,
                )
                session.add(record)
            record.successes = successes
            record.failures = failures
            record.score = score
            record.last_outcome = last_outcome
            if dimensions:
                record.dimensions_json = dimensions
            await session.commit()
            await session.refresh(record)
            return record

    async def query(self, namespace: str, dimensions: dict[str, Any]) -> list[ConfidenceRecord]:
        """Rollup/filter: records in ``namespace`` whose dimensions contain ``dimensions``."""
        async with self._session_factory() as session:
            stmt = select(ConfidenceRecord).where(ConfidenceRecord.namespace == namespace)
            if dimensions:
                stmt = stmt.where(ConfidenceRecord.dimensions_json.contains(dimensions))
            result = await session.execute(stmt)
            return list(result.scalars().all())
