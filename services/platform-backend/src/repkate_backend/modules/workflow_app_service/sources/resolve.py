"""Resolve every declared source of a page into its final result."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ..schemas import AppRecordOut, SourceResultOut
from ..spec.grammar.facts import SectionFacts
from ..spec.grammar.sources import Sort
from .aggregate import aggregate
from .groups import groups
from .latest import latest
from .predicates import Clock, compile_where
from .records import records
from .related import link_refusal, related
from .series import series


@dataclass
class SectionData:
    """One section's rows as already projected, plus the facts predicates need."""

    name: str
    facts: SectionFacts | None
    rows: list[AppRecordOut] = field(default_factory=list)
    #: Plain sentence when the store did not answer; rows are then empty.
    error: str | None = None
    #: Whether this section's store gives a row a key that survives rows moving
    #: — catalog metadata, and the one thing a link may be held on.
    key_stable: bool = False

    def kind_of(self, name: str) -> str | None:
        return self.facts.kind_of(name) if self.facts else None

    @property
    def stages(self) -> list[str]:
        return self.facts.stages if self.facts else []


#: `None` = the section that owns the page; a name = another section of the app.
Loader = Callable[[str | None], Awaitable[SectionData | None]]


@dataclass(frozen=True)
class Page:
    cursor: str | None = None
    sort: Sort | None = None
    limit: int | None = None


async def resolve(
    sources: dict[str, Any],
    *,
    load: Loader,
    state: dict[str, Any],
    clock: Clock,
    page: Page | None = None,
    record: AppRecordOut | None = None,
) -> dict[str, SourceResultOut]:
    out: dict[str, SourceResultOut] = {}
    for name, source in sources.items():
        out[name] = await resolve_one(
            source, load=load, state=state, clock=clock, page=page, record=record
        )
    return out


async def resolve_one(
    source: Any,
    *,
    load: Loader,
    state: dict[str, Any],
    clock: Clock,
    page: Page | None = None,
    record: AppRecordOut | None = None,
) -> SourceResultOut:
    kind = source.kind
    if kind == "history":
        return SourceResultOut(kind=kind, error="History is read per record")
    data = await load(source.of if kind == "latest" else source.section)
    if data is None:
        named = source.of if kind == "latest" else source.section
        return SourceResultOut(kind=kind, rows=[] if kind == "related" else None,
                               error=f"No part named {named!r}")
    if data.error:
        return SourceResultOut(
            kind=kind, rows=[] if kind in ("records", "related") else None, error=data.error
        )
    if kind == "latest":
        return SourceResultOut(kind=kind, text=latest(data.rows, source.field))

    where, problems = compile_where(source.where, state=state, kind_of=data.kind_of, clock=clock)
    error = "; ".join(problems) or None
    if kind == "related":
        return await _related(source, data, load=load, record=record, where=where, error=error)
    if kind == "records":
        page = page or Page()
        rows, next_cursor = records(
            data.rows,
            where=where,
            sort=page.sort or source.sort,
            kind_of=data.kind_of,
            cursor=page.cursor,
            limit=page.limit or source.page,
        )
        return SourceResultOut(kind=kind, rows=rows, next_cursor=next_cursor, error=error)
    if kind == "aggregate":
        return SourceResultOut(kind=kind, value=aggregate(data.rows, source, where=where), error=error)
    if kind == "series":
        return SourceResultOut(kind=kind, series=series(data.rows, source, where=where, clock=clock), error=error)
    if kind == "groups":
        return SourceResultOut(
            kind=kind, groups=groups(data.rows, source, where=where, stages=data.stages), error=error
        )
    return SourceResultOut(kind=kind, error=f"{kind!r} isn't a source the app knows")


async def _related(
    source: Any, data: SectionData, *, load: Loader, record: AppRecordOut | None, where: Any, error: str | None
) -> SourceResultOut:
    """The other section's rows that point at the open record. The link lives
    on THAT section (it holds this one's key), so this reads it from there."""
    owner = await load(None)
    if record is None or owner is None or owner.facts is None:
        return SourceResultOut(kind="related", rows=[], error="Linked rows are read per record")
    relation = data.facts.relation_to(owner.name) if data.facts else None
    if relation is None:
        return SourceResultOut(
            kind="related", rows=[],
            error=f"{data.name} rows don't say which {owner.facts.entity.lower()} they belong to",
        )
    refusal = link_refusal(
        relation, owner_entity=owner.facts.entity, key_stable=owner.key_stable
    )
    if refusal:
        return SourceResultOut(kind="related", rows=[], error=refusal)
    rows = [row for row in related(data.rows, record, relation) if where(row)]
    page = source.page
    return SourceResultOut(
        kind="related", rows=rows[:page],
        next_cursor=str(page) if len(rows) > page else None, error=error,
    )
