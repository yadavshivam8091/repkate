"""Sources — the data model a page reads, filled by the server (§4.2). A block
names a source by id; the source names the section and the fields."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .expressions import ItemRef
from .predicates import Predicate

#: Field-kind families the validator checks against (`FieldSpec.kind` values;
#: `updated`/`state`/`stage` are AppRecord natives every section has).
TIMESTAMP_KINDS = frozenset({"timestamp", "updated"})
NUMERIC_KINDS = frozenset({"currency", "quantity"})
GROUPABLE_KINDS = frozenset({"badge", "person", "reference", "stage", "state"})
TABLE_KINDS = frozenset({"table"})
LINK_KINDS = frozenset({"link"})


def _cfg(example: dict) -> ConfigDict:
    return ConfigDict(extra="forbid", json_schema_extra={"example": example})


class Sort(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str
    dir: Literal["asc", "desc"] = "desc"


class _Source(BaseModel):
    #: Prop name → field kinds it must have (None = any existing field).
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {}
    #: Section whose rows this reads; None = the section this layout belongs to.
    section: str | None = None
    #: Predicates on the section's fields.
    where: list[Predicate] = Field(default_factory=list)


class Records(_Source):
    """Rows of a section, filtered and sorted server-side. Feeds Table, Board,
    Cards, Timeline, Queue."""

    model_config = _cfg(
        {"kind": "records", "where": [{"kind": "eq", "field": "state", "value": "attention"}]}
    )
    kind: Literal["records"]
    sort: Sort | None = None
    #: Rows per page.
    page: int = Field(default=50, ge=1, le=200)


class Aggregate(_Source):
    """One number: a count of matching rows, or a sum of a numeric field. Feeds Stat."""

    model_config = _cfg(
        {"kind": "aggregate", "fn": "sum", "field": "amount",
         "where": [{"kind": "eq", "field": "stage", "value": "Open"}]}
    )
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {"field": NUMERIC_KINDS}
    kind: Literal["aggregate"]
    fn: Literal["count", "sum"] = "count"
    field: str | None = None

    @model_validator(mode="after")
    def _sum_needs_field(self) -> Aggregate:
        if self.fn == "sum" and not self.field:
            raise ValueError("aggregate sum needs a numeric `field`")
        return self


class Series(_Source):
    """Counts per period along a timestamp field, optionally split. Feeds Trend."""

    model_config = _cfg({"kind": "series", "by": "created", "period": "week", "split_by": "source"})
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {
        "by": TIMESTAMP_KINDS,
        "split_by": GROUPABLE_KINDS,
    }
    kind: Literal["series"]
    by: str
    period: Literal["day", "week", "month"] = "week"
    split_by: str | None = None


class Groups(_Source):
    """Counts per value of a badge/person/reference field. Feeds Breakdown."""

    model_config = _cfg({"kind": "groups", "by": "owner"})
    FIELD_PROPS: ClassVar[dict[str, frozenset[str] | None]] = {"by": GROUPABLE_KINDS}
    kind: Literal["groups"]
    by: str


class History(_Source):
    """Every automation touch on one record, oldest first. Feeds Detail history."""

    model_config = _cfg({"kind": "history", "record": {"$item": "key"}})
    kind: Literal["history"]
    record: ItemRef = Field(default_factory=lambda: ItemRef.model_validate({"$item": "key"}))


class Related(_Source):
    """The rows of ANOTHER section that belong to one record of this one (§7).

    `section` names that other section; the link column is the `Relation` that
    section declares back to this one, so the source carries no column of its
    own and nothing is matched by name. Resolved per record, server-side.
    """

    model_config = _cfg({"kind": "related", "section": "Complaints", "record": {"$item": "key"}})
    kind: Literal["related"]
    section: str
    record: ItemRef = Field(default_factory=lambda: ItemRef.model_validate({"$item": "key"}))
    sort: Sort | None = None
    #: Rows per page.
    page: int = Field(default=50, ge=1, le=200)


class Latest(_Source):
    """The newest value a named part produced for a field. Feeds Text."""

    model_config = _cfg({"kind": "latest", "of": "Monday summary", "field": "summary"})
    kind: Literal["latest"]
    #: The part's name.
    of: str
    field: str


Source = Annotated[
    Records | Aggregate | Series | Groups | History | Related | Latest, Field(discriminator="kind")
]

SOURCES: dict[str, type[_Source]] = {
    "records": Records,
    "aggregate": Aggregate,
    "series": Series,
    "groups": Groups,
    "history": History,
    "related": Related,
    "latest": Latest,
}
