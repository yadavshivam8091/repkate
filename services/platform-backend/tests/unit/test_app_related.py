"""Related records (§7): open a record, see what belongs to it.

A child row holds the parent's key in one of its own columns, so a link is an
exact lookup. Whether it may be held on the parent's OWN key is a property of
the store, and the catalog says which — never a name in code.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from scripts.seed_capability_store import STORE_ROLES

from repkate_backend.modules.workflow_app_service.schemas import AppRecordOut
from repkate_backend.modules.workflow_app_service.sources.predicates import Clock
from repkate_backend.modules.workflow_app_service.sources.resolve import SectionData, resolve_one
from repkate_backend.modules.workflow_app_service.spec.grammar.facts import (
    FactColumn,
    SectionFacts,
)
from repkate_backend.modules.workflow_app_service.spec.grammar.sources import Related

CLOCK = Clock(datetime(2026, 9, 12, tzinfo=UTC), UTC)

CUSTOMERS = [
    AppRecordOut(ref="2", subject="Asha Traders", fields={"customer_id": "CUST-1"}),
    AppRecordOut(ref="3", subject="Ravi Stores", fields={"customer_id": "CUST-2"}),
]
COMPLAINTS = [
    AppRecordOut(ref="r1", subject="Late delivery", stage="Open", fields={"customer_id": "CUST-1"}),
    AppRecordOut(ref="r2", subject="Wrong item", stage="Open", fields={"customer_id": "CUST-2"}),
    AppRecordOut(ref="r3", subject="Damaged box", stage="Done", fields={"customer_id": "CUST-1"}),
]


def facts(section: str, entity: str, relations: list[dict[str, Any]] | None = None) -> SectionFacts:
    return SectionFacts(
        section=section,
        entity=entity,
        columns=[FactColumn(name="customer_id", label="Customer id")],
        relations=relations or [],
    )


def loader(owner: SectionData, other: SectionData | None):
    async def load(name: str | None) -> SectionData | None:
        return owner if name is None else other
    return load


async def run(
    *,
    key: str | None,
    key_stable: bool,
    other: SectionData | None = None,
    owner_error: str | None = None,
    section: str = "Complaints",
    where: list[dict[str, Any]] | None = None,
    record: AppRecordOut | None = None,
):
    owner = SectionData(
        name="Customers",
        facts=facts("Customers", "Customer"),
        rows=CUSTOMERS,
        error=owner_error,
        key_stable=key_stable,
    )
    if other is None:
        other = SectionData(
            name="Complaints",
            facts=facts(
                "Complaints",
                "Complaint",
                [{"section": "Customers", "field": "customer_id", "key": key}],
            ),
            rows=COMPLAINTS,
        )
    return await resolve_one(
        Related.model_validate({"kind": "related", "section": section, "where": where or []}),
        load=loader(owner, other),
        state={},
        clock=CLOCK,
        record=record if record is not None else CUSTOMERS[0],
    )


# ── the link itself ─────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_a_stable_key_links_on_the_record_key_itself() -> None:
    """The store gives every row a lasting id, so the child holds that id."""
    rows = [
        AppRecordOut(ref="r1", subject="Late delivery", fields={"customer": "2"}),
        AppRecordOut(ref="r2", subject="Wrong item", fields={"customer": "3"}),
    ]
    other = SectionData(
        name="Complaints",
        facts=facts("Complaints", "Complaint", [{"section": "Customers", "field": "customer"}]),
        rows=rows,
    )
    result = await run(key=None, key_stable=True, other=other)
    assert [r.subject for r in result.rows or []] == ["Late delivery"]
    assert result.error is None


@pytest.mark.anyio
async def test_the_id_column_path_works_when_the_key_is_a_position() -> None:
    """The parent keeps a plain id of its own; the link holds on that instead."""
    result = await run(key="customer_id", key_stable=False)
    assert [r.subject for r in result.rows or []] == ["Late delivery", "Damaged box"]


@pytest.mark.anyio
async def test_an_unstable_key_refuses_to_link_on_the_raw_key() -> None:
    """A key that is a POSITION comes back a plain sentence, not wrong rows."""
    result = await run(key=None, key_stable=False)
    assert result.rows == []
    assert "lasting id" in (result.error or "")
    assert "row" not in (result.error or "").lower()


@pytest.mark.anyio
async def test_a_records_where_still_applies_to_the_linked_rows() -> None:
    result = await run(
        key="customer_id",
        key_stable=False,
        where=[{"kind": "eq", "field": "stage", "value": "Open"}],
    )
    assert [r.subject for r in result.rows or []] == ["Late delivery"]


# ── refusals, each a plain sentence and never a crash ───────────────────────


@pytest.mark.anyio
async def test_a_link_naming_a_section_that_is_not_in_the_app_is_refused() -> None:
    result = await resolve_one(
        Related.model_validate({"kind": "related", "section": "Deliveries"}),
        load=loader(
            SectionData(name="Customers", facts=facts("Customers", "Customer"), rows=CUSTOMERS),
            None,
        ),
        state={},
        clock=CLOCK,
        record=CUSTOMERS[0],
    )
    assert result.rows == [] and result.error == "No part named 'Deliveries'"


def test_the_validator_drops_a_detail_link_to_a_section_the_app_lacks() -> None:
    from repkate_backend.modules.workflow_app_service.spec.grammar.blocks import Interface
    from repkate_backend.modules.workflow_app_service.spec.validate import validate_interface

    interface = Interface.model_validate({
        "sources": {"rows": {"kind": "records"}},
        "layout": {
            "root": "page",
            "elements": {
                "page": {"type": "Page", "children": ["t"]},
                "t": {"type": "Table", "props": {"source": "rows", "columns": ["subject"]}},
            },
        },
        "detail": {"related": ["Complaints", "Deliveries"]},
    })
    sf = SectionFacts(section="Customers", entity="Customer", sections=["Complaints"])
    review = validate_interface(interface, sf)
    assert review.interface.detail is not None
    assert review.interface.detail.related == ["Complaints"]
    assert any("Deliveries" in note.message for note in review.notes)


@pytest.mark.anyio
async def test_a_section_that_keeps_no_link_back_says_so_plainly() -> None:
    other = SectionData(name="Complaints", facts=facts("Complaints", "Complaint"), rows=COMPLAINTS)
    result = await run(key=None, key_stable=True, other=other)
    assert result.rows == []
    assert result.error == "Complaints rows don't say which customer they belong to"


@pytest.mark.anyio
async def test_a_store_that_cannot_answer_gives_a_plain_sentence() -> None:
    other = SectionData(
        name="Complaints",
        facts=facts("Complaints", "Complaint", [{"section": "Customers", "field": "customer_id"}]),
        error="Airtable isn't connected",
    )
    result = await run(key=None, key_stable=True, other=other)
    assert result.rows == [] and result.error == "Airtable isn't connected"


@pytest.mark.anyio
async def test_without_a_record_there_is_nothing_to_link_to() -> None:
    result = await run(key="customer_id", key_stable=False, record=AppRecordOut(ref="", subject=""))
    assert result.rows == []


# ── the flag itself is catalog metadata, seeded honestly ────────────────────


def test_the_seeded_stability_flag_follows_what_the_key_actually_is() -> None:
    listers = {
        ref: meta for ref, meta in STORE_ROLES.items() if meta.get("role") == "list_rows"
    }
    assert listers, "no store is tagged as a row lister"
    for ref, meta in listers.items():
        assert "key_stable" in meta, f"{ref} does not say whether its key is stable"
    # A key the store assigns to the record is stable; a row NUMBER is a
    # position and shifts under the record, so nothing may be linked on it.
    by_key = {meta["key"]: meta["key_stable"] for meta in listers.values()}
    assert by_key == {"row": False, "id": True}
