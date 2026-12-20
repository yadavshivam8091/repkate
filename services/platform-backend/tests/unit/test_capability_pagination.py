"""Paged + filtered catalog listing.

The unpaged list was ~8,300 rows / 6 MB for a screen that renders ~50, so every
caller now asks for the slice it shows. These pin the cursor walk and the filters
that make that slice correct.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.capabilities.models import (
    CapabilityKind,
    CapabilityRow,
    ConnectionType,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.service import (
    CapabilitiesService,
)


class _Readiness:
    async def get_readiness(self, account_id: str, workflow_id: str | None = None) -> Any:
        class R:
            integration_refs: set[str] = set()
            credential_refs: set[str] = set()
            profile_refs: set[str] = set()

        return R()


def _provider(name: str, *, show: bool = True, tier: str | None = "f1") -> CapabilityRow:
    return CapabilityRow(
        ref=f"connector_ref:{name}",
        capability_ref="",
        kind=CapabilityKind.provider,
        label=name.title(),
        description=f"{name} integration",
        params=[],
        connection_type=ConnectionType.credential,
        deep_link=None,
        requires_connection=True,
        invokable=False,
        enabled=True,
        available=True,
        icon_url=None,
        sort_order=1,
        show_on_ui=show,
        featured_tier=tier,
    )


def _action(provider: str, action: str) -> CapabilityRow:
    return CapabilityRow(
        ref=f"connector_ref:{provider}:{action}",
        capability_ref=f"connector.{provider}.{action}",
        kind=CapabilityKind.action,
        label=action,
        description=f"{provider} {action}",
        params=[],
        connection_type=None,
        deep_link=None,
        requires_connection=True,
        invokable=True,
        enabled=True,
        available=True,
        icon_url=None,
        sort_order=2,
        show_on_ui=True,
        featured_tier=None,
    )


class _Repo:
    def __init__(self, rows: list[CapabilityRow]) -> None:
        self._rows = rows

    async def list_enabled(self) -> list[CapabilityRow]:
        return self._rows

    async def list_provider_icons(self) -> list[CapabilityRow]:
        return [r for r in self._rows if r.kind == CapabilityKind.provider]

    async def get_provider(self, ref: str) -> CapabilityRow | None:
        return next((r for r in self._rows if r.ref == ref), None)


def _service(rows: list[CapabilityRow]) -> CapabilitiesService:
    return CapabilitiesService(_Repo(rows), _Readiness())  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_cursor_walks_every_row_exactly_once() -> None:
    """The property that matters for infinite scroll: no gaps, no repeats."""
    rows = [_provider(f"p{i:02d}") for i in range(25)]
    service = _service(rows)

    seen: list[str] = []
    cursor: str | None = None
    for _ in range(10):  # bounded so a broken cursor cannot spin forever
        page = await service.list_capabilities_page("a", limit=10, cursor=cursor)
        seen.extend(item.ref for item in page.items)
        cursor = page.next_cursor
        if cursor is None:
            break

    assert cursor is None, "pagination did not terminate"
    assert len(seen) == 25
    assert len(set(seen)) == 25


@pytest.mark.asyncio
async def test_last_page_reports_no_next_cursor() -> None:
    service = _service([_provider(f"p{i}") for i in range(5)])

    page = await service.list_capabilities_page("a", limit=10)

    assert len(page.items) == 5
    assert page.next_cursor is None


@pytest.mark.asyncio
async def test_visible_only_hides_uncurated_providers() -> None:
    service = _service([_provider("shown", show=True), _provider("hidden", show=False)])

    page = await service.list_capabilities_page("a", visible_only=True)

    assert [item.ref for item in page.items] == ["connector_ref:shown"]


@pytest.mark.asyncio
async def test_parent_ref_returns_only_that_providers_actions() -> None:
    service = _service(
        [
            _provider("slack"),
            _action("slack", "send"),
            _provider("gmail"),
            _action("gmail", "send"),
        ]
    )

    page = await service.list_capabilities_page(
        "a", kind=CapabilityKind.action, parent_ref="connector_ref:slack"
    )

    assert [item.ref for item in page.items] == ["connector_ref:slack:send"]


@pytest.mark.asyncio
async def test_search_matches_label_or_description() -> None:
    service = _service([_provider("razorpay"), _provider("stripe")])

    by_label = await service.list_capabilities_page("a", search="RAZOR")
    by_description = await service.list_capabilities_page("a", search="stripe integration")

    assert [i.label for i in by_label.items] == ["Razorpay"]
    assert [i.label for i in by_description.items] == ["Stripe"]


@pytest.mark.asyncio
async def test_filters_apply_before_paging() -> None:
    """Otherwise a page could come back empty while more matches exist further
    down the unfiltered list, and the scroll would stop early."""
    rows = [_provider("visible", show=True)] + [
        _provider(f"hidden{i}", show=False) for i in range(50)
    ]
    service = _service(rows)

    page = await service.list_capabilities_page("a", visible_only=True, limit=10)

    assert len(page.items) == 1
    assert page.next_cursor is None


@pytest.mark.asyncio
async def test_tier_order_survives_page_boundaries() -> None:
    """The regression that made tiers look broken: the catalog is alphabetical,
    so paging it directly put an f1 provider on page 5 while the client could
    only sort the page it already had. Ranking must happen before the slice."""
    rows = [
        _provider("zulip", tier=None),  # alphabetically last, untiered
        _provider("aaa_tool", tier=None),  # alphabetically first, untiered
        _provider("razorpay", tier="f1"),  # should lead despite the "r"
        _provider("slack", tier="f2"),
        _provider("trello", tier="f3"),
    ]
    service = _service(rows)

    walked: list[str] = []
    cursor: str | None = None
    for _ in range(10):
        page = await service.list_capabilities_page("a", limit=2, cursor=cursor)
        walked.extend(item.label for item in page.items)
        cursor = page.next_cursor
        if cursor is None:
            break

    assert walked == ["Razorpay", "Slack", "Trello", "Aaa_Tool", "Zulip"]


@pytest.mark.asyncio
async def test_a_malformed_cursor_restarts_instead_of_erroring() -> None:
    service = _service([_provider(f"p{i}") for i in range(3)])

    page = await service.list_capabilities_page("a", cursor="not-a-number", limit=2)

    assert len(page.items) == 2
