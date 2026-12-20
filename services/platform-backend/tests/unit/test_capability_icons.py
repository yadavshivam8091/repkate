"""Icon resolution: self-hosted file → catalog URL → 404.

The ordering matters for a reason beyond preference: serving locally is what
keeps the upstream CDN the catalog was generated from out of the browser.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from repkate_backend.modules.workflow_service.catalog.capabilities.icons import IconStore
from repkate_backend.modules.workflow_service.catalog.capabilities.models import (
    CapabilityKind,
    CapabilityRow,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.service import (
    CapabilitiesService,
)


def _store(tmp_path: Path, *names: str) -> IconStore:
    for name in names:
        (tmp_path / name).write_bytes(b"\x89PNG\r\n\x1a\n")
    return IconStore(tmp_path)


@pytest.mark.parametrize(
    "evil",
    [
        "../../etc/passwd",
        "../icons/slack",
        "/etc/passwd",
        "slack/../../../etc/passwd",
        "..",
        "slack.png",  # the extension is ours to add, never the caller's
        "Slack",  # provider names are lowercase; uppercase is not a provider
    ],
)
def test_a_connector_name_can_never_escape_the_icons_directory(tmp_path: Path, evil: str) -> None:
    """``connector`` comes straight off the URL path, so this is a file-read
    boundary, not just a lookup."""
    assert _store(tmp_path, "slack.png").find(evil) is None


def test_finds_a_local_icon_and_reports_its_media_type(tmp_path: Path) -> None:
    found = _store(tmp_path, "slack.png").find("slack")

    assert found is not None
    assert found.path.name == "slack.png"
    assert found.media_type == "image/png"


def test_missing_icon_is_absent_not_an_error(tmp_path: Path) -> None:
    assert _store(tmp_path, "slack.png").find("gmail") is None


def test_available_lists_only_image_files(tmp_path: Path) -> None:
    store = _store(tmp_path, "slack.png", "gmail.svg")
    (tmp_path / "notes.txt").write_text("not an icon")

    assert store.available() == {"slack", "gmail"}


class _Repo:
    def __init__(self, rows: list[CapabilityRow]) -> None:
        self._rows = rows

    async def list_provider_icons(self) -> list[CapabilityRow]:
        return self._rows

    async def get_provider(self, ref: str) -> CapabilityRow | None:
        return next((row for row in self._rows if row.ref == ref), None)


def _provider(connector: str, icon_url: str | None) -> CapabilityRow:
    return CapabilityRow(
        ref=f"connector_ref:{connector}",
        capability_ref="",
        kind=CapabilityKind.provider,
        label=connector.title(),
        description="",
        params=[],
        connection_type="credential",
        deep_link=None,
        requires_connection=True,
        invokable=False,
        enabled=True,
        available=True,
        icon_url=icon_url,
        sort_order=10,
    )


@pytest.mark.asyncio
async def test_bulk_map_prefers_the_local_route_over_a_third_party_url(tmp_path: Path) -> None:
    """A provider we ship an icon for must not hand the browser the upstream CDN
    link, even though the catalog row still records one."""
    service = CapabilitiesService(
        _Repo([_provider("slack", "https://cdn.activepieces.com/pieces/slack.png")]),  # type: ignore[arg-type]
        readiness=None,  # type: ignore[arg-type]
        icons=_store(tmp_path, "slack.png"),
    )

    icons = await service.list_icons()

    assert icons["slack"] == "/api/v1/capabilities/icons/slack"


@pytest.mark.asyncio
async def test_bulk_map_falls_back_to_the_catalog_url_when_no_file_ships(tmp_path: Path) -> None:
    service = CapabilitiesService(
        _Repo([_provider("obscure", "https://example.test/obscure.png")]),  # type: ignore[arg-type]
        readiness=None,  # type: ignore[arg-type]
        icons=_store(tmp_path),
    )

    icons = await service.list_icons()

    assert icons["obscure"] == "https://example.test/obscure.png"


@pytest.mark.asyncio
async def test_the_picker_list_carries_the_same_icon_url_as_the_bulk_map(tmp_path: Path) -> None:
    """The picker reads ``icon_url`` off each row, the bulk map is a separate
    method — they must agree. They did not: the picker returned the raw column,
    which is NULL for every imported provider, so the UI rendered no icons while
    /icons looked fine."""

    class _Readiness:
        async def get_readiness(self, account_id: str, workflow_id: str | None = None):
            class R:
                integration_refs: set[str] = set()
                credential_refs: set[str] = set()
                profile_refs: set[str] = set()

            return R()

    repo = _Repo([_provider("slack", None)])
    repo.list_enabled = repo.list_provider_icons  # type: ignore[attr-defined]
    service = CapabilitiesService(
        repo,  # type: ignore[arg-type]
        readiness=_Readiness(),  # type: ignore[arg-type]
        icons=_store(tmp_path, "slack.png"),
    )

    listed = await service.list_capabilities("acct_1")
    bulk = await service.list_icons()

    assert listed[0].icon_url == bulk["slack"] == "/api/v1/capabilities/icons/slack"


@pytest.mark.asyncio
async def test_a_provider_with_neither_is_simply_absent(tmp_path: Path) -> None:
    service = CapabilitiesService(
        _Repo([_provider("bare", None)]),  # type: ignore[arg-type]
        readiness=None,  # type: ignore[arg-type]
        icons=_store(tmp_path),
    )

    assert await service.list_icons() == {}
