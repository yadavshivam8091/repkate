"""What a section IS, as the recipes and the layout validator see it: columns
with kinds and `set_by`, stages, parts, store. Plain data — the conversation
module passes it as a dict and never imports this package."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SetBy = Literal["person", "automation"]

#: AppRecord natives every section shows; `stage` exists only with stages.
_NATIVE_KINDS = {"subject": "subject", "state": "state", "updated": "updated"}


class FactColumn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    label: str
    kind: str = "field"
    set_by: SetBy = "automation"


class Relation(BaseModel):
    """How one section's rows belong to another's (§7).

    A record already has a key, so a link is an exact lookup, never a name
    match: a child row holds the parent's key in one of its OWN columns.

    `key` exists because stability is a property of the STORE, not of any
    product: some stores hand out an identity that survives anything, others a
    POSITION that shifts when rows move. Where the key is stable, `key` is None
    and the link matches the parent's own key. Where it is not, the plan gives
    the parent a plain id column and `key` names it, so the link holds
    regardless of what the store does to row positions.
    """

    model_config = ConfigDict(extra="forbid")
    #: The other section, by name.
    section: str
    #: THIS section's field holding that section's key.
    field: str
    #: The OTHER section's field holding the value; None = its own record key.
    key: str | None = None


class FactPart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    #: Declared input names.
    inputs: list[str] = Field(default_factory=list)


class SectionFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section: str
    #: The record word ("Lead").
    entity: str = "Record"
    columns: list[FactColumn] = Field(default_factory=list)
    stages: list[str] = Field(default_factory=list)
    stages_set_by: SetBy = "automation"
    parts: list[FactPart] = Field(default_factory=list)
    has_store: bool = False
    has_attachments: bool = False
    #: Other sections `open`/`export`/sources may name.
    sections: list[str] = Field(default_factory=list)
    #: Which of THIS section's fields hold another section's key.
    relations: list[Relation] = Field(default_factory=list)
    #: Sections whose rows belong to this one — the other end of their links.
    related: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)

    def kind_of(self, name: str) -> str | None:
        """The field's kind, or None when the section has no such field."""
        for column in self.columns:
            if column.name == name:
                return column.kind
        if name == "stage":
            return "stage" if self.stages else None
        return _NATIVE_KINDS.get(name)

    def set_by(self, name: str) -> SetBy | None:
        if name == "stage":
            return self.stages_set_by if self.stages else None
        for column in self.columns:
            if column.name == name:
                return column.set_by
        return None

    def first(self, kinds: frozenset[str] | set[str], *, exclude: set[str] | None = None) -> str | None:
        for column in self.columns:
            if column.kind in kinds and column.name not in (exclude or set()):
                return column.name
        return None

    def person_fields(self) -> list[str]:
        return [c.name for c in self.columns if c.set_by == "person"]

    def relation_to(self, section: str) -> Relation | None:
        """This section's link to that one, or None when it declares none."""
        return next((r for r in self.relations if r.section == section), None)

    def part(self, name: str) -> FactPart | None:
        return next((p for p in self.parts if p.name == name), None)
