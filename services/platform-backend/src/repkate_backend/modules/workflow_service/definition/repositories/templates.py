"""Workflow template repository — resolve blueprints by id or slug. Standard ``create`` + ``get(id)`` come from :class:`GenericRepository` (identical"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select

from repkate_backend.core.persistence import GenericRepository
from repkate_backend.modules.workflow_service.definition.models import WorkflowTemplate


def _parse_cursor(cursor: str) -> datetime:
    value = datetime.fromisoformat(cursor)
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


#: Words that carry no intent — every "set this up" sentence has them, so
#: counting them would score every template against every sentence.
_STOP = frozenset({
    "a", "an", "the", "and", "or", "but", "if", "then", "to", "of", "in", "on", "at",
    "for", "with", "from", "by", "as", "is", "are", "was", "be", "been", "it", "its",
    "this", "that", "these", "those", "my", "our", "me", "we", "i", "you", "your", "when",
    "every", "each", "all", "any", "some", "into", "out", "up", "down", "do", "does", "did",
    "should", "would", "can", "will", "want", "need", "make", "get", "got", "new", "one",
    "so", "just", "also", "please", "track", "tracking", "keep",
})


def _stem(word: str) -> str:
    """Plural and common verb endings only — "applications" and "application"
    are one intent, and a real stemmer is a dependency that buys nothing more."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("es"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    return word


def _words(text: str) -> set[str]:
    return {
        _stem(w) for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) > 1 and w not in _STOP
    }


def rank_templates(
    query: str, templates: list[WorkflowTemplate], *, limit: int = 3,
) -> list[WorkflowTemplate]:
    """The templates that plausibly do what `query` describes, best first.

    Share of the ASKED words each template's name/description/tags/category
    covers — never share of the template, or a big one would match everything.
    A single overlapping word is not a match unless the query was one word;
    below a third of the words covered, nothing is worth surfacing. Same
    heuristic the web client ranks its in-memory shelf with.
    """
    asked = _words(query)
    if not asked:
        return []
    # A query that quotes a template's name ("start with 'Invoice Chaser'")
    # is that template, whatever the word arithmetic says.
    spoken = " ".join(query.lower().split())
    scored: list[tuple[float, int, int, WorkflowTemplate]] = []
    for index, template in enumerate(templates):
        meta = template.metadata_json or {}
        raw_tags = meta.get("tags")
        tags = raw_tags if isinstance(raw_tags, list) else []
        name_words = _words(template.name or "")
        haystack = name_words | _words(
            " ".join([
                template.description or "",
                str(meta.get("category") or template.category or ""),
                " ".join(str(t) for t in tags),
            ])
        )
        hits = len(asked & haystack)
        score = hits / len(asked)
        name = " ".join((template.name or "").lower().split())
        if name and name in spoken:
            score, hits = 1.0, len(asked)
        if score >= 0.34 and (hits >= 2 or len(asked) == 1):
            # Ties break on words matched in the NAME: a description mentions
            # WhatsApp in passing, a name that says it is about it.
            scored.append((-score, -len(asked & name_words), index, template))
    scored.sort(key=lambda row: row[:3])
    return [template for *_, template in scored[:limit]]


class WorkflowTemplateRepository(GenericRepository[WorkflowTemplate]):
    model = WorkflowTemplate

    # create() and get(template_id) are inherited from GenericRepository.

    @staticmethod
    def _visible(
        account_id: str,
        *,
        category: str | None,
        kind: str | None,
        featured: bool | None,
    ) -> list[ColumnElement[bool]]:
        """What "a template this account can see" means, in one place.

        Shared by the page and its count on purpose: a count derived from a
        different predicate than the list it labels is worse than no count, and
        that is exactly what a client counting `items` against a capped `limit`
        was producing.
        """
        clauses: list[ColumnElement[bool]] = [
            WorkflowTemplate.status == "active",
            #: Hidden only when `visible` is explicitly false, so a row that has
            #: never heard of the flag still shows. `IS DISTINCT FROM` rather than
            #: `!=` because the key is absent on most rows and `NULL != 'false'`
            #: is NULL, which would quietly hide everything it was meant to keep.
            WorkflowTemplate.metadata_json["visible"].astext.is_distinct_from("false"),
            or_(
                WorkflowTemplate.account_id.is_(None),
                WorkflowTemplate.account_id == account_id,
            ),
        ]
        if category is not None:
            clauses.append(WorkflowTemplate.metadata_json["category"].astext == category)
        if kind is not None:
            #: A column, unlike `category` above: it is derived from the stored
            #: document at write, so there is nothing in `metadata_json` to read.
            clauses.append(WorkflowTemplate.kind == kind)
        if featured is not None:
            #: Stored inside `metadata_json`, and absent on most rows — so
            #: "featured" is an explicit true and everything else is not.
            is_featured = WorkflowTemplate.metadata_json["is_featured"].astext == "true"
            clauses.append(is_featured if featured else ~is_featured)
        return clauses

    async def list_for_account(
        self,
        account_id: str,
        *,
        category: str | None = None,
        kind: str | None = None,
        featured: bool | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> list[WorkflowTemplate]:
        """Platform-curated templates (account_id NULL) + this account's saved ones,
        newest first. ``category`` filters on ``metadata_json->>'category'``, and
        ``kind`` on the ``kind`` column, and ``featured`` on
        ``metadata_json->>'is_featured'`` — the promoted few, for a
        caller that shows three cards and must not fetch a hundred to find them.
        A template with ``metadata_json->>'visible' = 'false'`` is withheld from
        every caller; read it off disk in ``catalog/templates`` to review it."""
        async with self._session_factory() as session:
            stmt = select(WorkflowTemplate).where(
                *self._visible(account_id, category=category, kind=kind, featured=featured)
            )
            if cursor:
                stmt = stmt.where(WorkflowTemplate.created_at < _parse_cursor(cursor))
            stmt = stmt.order_by(WorkflowTemplate.created_at.desc()).limit(limit)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def search_for_account(
        self,
        account_id: str,
        query: str,
        *,
        kind: str | None = "workflow",
        limit: int = 3,
    ) -> list[WorkflowTemplate]:
        """The visible templates that plausibly do what `query` describes,
        best first — the same `_visible` set the gallery shows, ranked by
        `rank_templates`. Receipt-sized: callers take id/name/description.
        """
        # ponytail: loads the whole visible shelf (tens of rows) and ranks in
        # Python; move the match into SQL (tsvector) if the shelf grows past a
        # few hundred.
        async with self._session_factory() as session:
            stmt = select(WorkflowTemplate).where(
                *self._visible(account_id, category=None, kind=kind, featured=None)
            )
            rows = list((await session.execute(stmt)).scalars().all())
        return rank_templates(query, rows, limit=limit)

    async def count_for_filters(
        self,
        account_id: str,
        *,
        category: str | None = None,
        kind: str | None = None,
        featured: bool | None = None,
    ) -> int:
        """How many templates match — the whole set, not the page.

        Deliberately NOT cursor-aware: the number labels the shelf, so it has to
        be the size of the shelf. Affordable because the table holds tens of rows
        and the filter is the same one the page uses.
        """
        async with self._session_factory() as session:
            stmt = (
                select(func.count())
                .select_from(WorkflowTemplate)
                .where(*self._visible(account_id, category=category, kind=kind, featured=featured))
            )
            return int((await session.execute(stmt)).scalar_one())

    async def get_for_account(
        self, template_id: str, account_id: str
    ) -> WorkflowTemplate | None:
        """A template visible to the account (curated or account-owned)."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowTemplate).where(
                    WorkflowTemplate.id == template_id,
                    or_(
                        WorkflowTemplate.account_id.is_(None),
                        WorkflowTemplate.account_id == account_id,
                    ),
                )
            )
            return result.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> WorkflowTemplate | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowTemplate).where(WorkflowTemplate.slug == slug)
            )
            return result.scalar_one_or_none()

    async def list_all(
        self,
        *,
        status: str | None = None,
        category: str | None = None,
        limit: int = 200,
        cursor: str | None = None,
    ) -> list[WorkflowTemplate]:
        """Every template regardless of status or owning account — ops only.
        The customer-facing `list_for_account` deliberately can't see this."""
        async with self._session_factory() as session:
            stmt = select(WorkflowTemplate)
            if status is not None:
                stmt = stmt.where(WorkflowTemplate.status == status)
            if category is not None:
                stmt = stmt.where(
                    WorkflowTemplate.metadata_json["category"].astext == category
                )
            if cursor:
                stmt = stmt.where(WorkflowTemplate.created_at < _parse_cursor(cursor))
            stmt = stmt.order_by(WorkflowTemplate.created_at.desc()).limit(limit)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def get_any(self, template_id: str) -> WorkflowTemplate | None:
        """A template by id, any status, any owning account — ops only."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowTemplate).where(WorkflowTemplate.id == template_id)
            )
            return result.scalar_one_or_none()

    async def replace_content(
        self,
        template_id: str,
        *,
        workflow_json: dict[str, Any],
        metadata_json: dict[str, Any],
    ) -> WorkflowTemplate:
        """Overwrite one template's document and metadata wholesale — ops only.

        Whole-object assignment rather than a JSONB path update: the caller has
        already read the row, edited a copy and is writing it back, so a partial
        update would need the two halves to agree about what changed. Assigning
        both also makes the mutation visible to SQLAlchemy without a
        ``flag_modified`` call, which JSONB in-place edits silently need.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowTemplate).where(WorkflowTemplate.id == template_id)
            )
            template = result.scalar_one()
            template.workflow_json = workflow_json
            template.metadata_json = metadata_json
            await session.commit()
            await session.refresh(template)
            return template
