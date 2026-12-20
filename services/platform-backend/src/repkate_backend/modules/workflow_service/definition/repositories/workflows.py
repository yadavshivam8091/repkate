"""Workflow (draft) repository — create/update/get/archive the durable workflow."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from repkate_backend.core.persistence import GenericRepository
from repkate_backend.modules.workflow_service.definition.models import Workflow, WorkflowVersion


def _parse_cursor(cursor: str) -> datetime:
    """Parse a keyset cursor (ISO-8601 ``created_at``) into a tz-aware datetime."""
    value = datetime.fromisoformat(cursor)
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class WorkflowRepository(GenericRepository[Workflow]):
    """``create`` inherited from GenericRepository; the account-scoped get/update,
    the archived-excluding list, and the resource-ref reverse lookup stay custom."""

    model = Workflow

    async def get(self, workflow_id: str, account_id: str) -> Workflow | None:
        # Direct tenant-scoped query — NOT via ``get_for_account`` (its base-class
        # body calls ``self.get(id_)`` with one arg, which would dispatch back to
        # THIS 2-arg override and raise a TypeError every time).
        async with self._session_factory() as session:
            result = await session.execute(
                select(Workflow).where(
                    Workflow.id == workflow_id, Workflow.account_id == account_id
                )
            )
            return result.scalars().first()

    async def account_of(self, workflow_id: str) -> str | None:
        """Which account owns this workflow, with NO tenant scope on the query.

        Only for service-to-service callers that legitimately have no account in
        hand — the execution engine asks for a plan by workflow + version id and
        nothing else. Guarded by the shared service token at the route.
        """
        async with self._session_factory() as session:
            return await session.scalar(
                select(Workflow.account_id).where(Workflow.id == workflow_id)
            )

    async def find_by_resource_ref(self, account_id: str, ref: str) -> list[Workflow]:
        """Workflows whose active version uses ``ref`` — reverse lookup for
        delete-warnings + "which workflows use credential/tool X" (JSONB ``@>``)."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(Workflow).where(
                    Workflow.account_id == account_id,
                    Workflow.resource_refs.contains([ref]),
                    Workflow.status != "archived",
                )
            )
            return list(result.scalars().all())

    async def list_by_account(
        self,
        account_id: str,
        *,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> list[Workflow]:
        """The account's workflows, newest first. Keyset-paginated on
        ``created_at`` (``cursor`` = the previous page's last ``created_at``).

        Archived rows are excluded unless ``status="archived"`` asks for them.
        """
        async with self._session_factory() as session:
            stmt = select(Workflow).where(Workflow.account_id == account_id)
            # Archived is hidden by DEFAULT, not unconditionally: asking for it
            # explicitly has to return it, or an "Archived" filter can only ever
            # be empty. The old unconditional `status != "archived"` ANDed with
            # `status == "archived"` — a query that cannot match a row.
            if status is None:
                stmt = stmt.where(Workflow.status != "archived")
            else:
                stmt = stmt.where(Workflow.status == status)
            if cursor:
                stmt = stmt.where(Workflow.created_at < _parse_cursor(cursor))
            stmt = stmt.order_by(Workflow.created_at.desc()).limit(limit)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def count_by_account(self, account_id: str, *, status: str | None = None) -> int:
        """How many workflows the account has, matching the SAME predicate as
        ``list_by_account``. Kept next to it so the two cannot drift — a total
        that counts a different set from the rows is worse than no total."""
        async with self._session_factory() as session:
            # Same predicate as list_by_account, deliberately — a total that
            # counts a different set from the rows is worse than no total.
            stmt = select(func.count()).select_from(Workflow).where(
                Workflow.account_id == account_id
            )
            if status is None:
                stmt = stmt.where(Workflow.status != "archived")
            else:
                stmt = stmt.where(Workflow.status == status)
            return int((await session.execute(stmt)).scalar_one())

    async def capability_refs_for(self, version_ids: list[str]) -> dict[str, list[str]]:
        """``{version_id: [capabilityRef, ...]}`` for a PAGE of workflows.

        One query for the whole page, not one per row: the list view needs the
        providers each workflow touches, and N round-trips for a 50-row table is
        the difference between a list endpoint and a fan-out.

        Returns refs verbatim (``connector.gmail.send_email``); the caller maps
        them to provider names, so a change in ref format stays in one place.
        """
        if not version_ids:
            return {}
        async with self._session_factory() as session:
            rows = await session.execute(
                select(WorkflowVersion.id, WorkflowVersion.workflow_json).where(
                    WorkflowVersion.id.in_(version_ids)
                )
            )
            out: dict[str, list[str]] = {}
            for version_id, document in rows.all():
                steps = (document or {}).get("steps") or []
                refs = [
                    str(step.get("capabilityRef"))
                    for step in steps
                    if isinstance(step, dict) and step.get("capabilityRef")
                ]
                out[str(version_id)] = refs
            return out

    async def update(self, workflow_id: str, account_id: str, **fields: Any) -> Workflow | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Workflow).where(
                    Workflow.id == workflow_id, Workflow.account_id == account_id
                )
            )
            workflow = result.scalar_one_or_none()
            if workflow is None:
                return None
            for key, value in fields.items():
                setattr(workflow, key, value)
            workflow.updated_at = datetime.now(UTC)
            await session.commit()
            await session.refresh(workflow)
            return workflow
