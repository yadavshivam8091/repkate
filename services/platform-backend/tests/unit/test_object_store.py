"""ObjectStore over the local storage adapter (browser-profile bundle path)."""

from __future__ import annotations

import pytest

from repkate_backend.modules.integration_service.storage import (
    LocalStorageAdapter,
    ObjectStore,
    StorageBackendError,
)


@pytest.mark.asyncio
async def test_store_then_get_roundtrips(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = ObjectStore(LocalStorageAdapter(str(tmp_path)))

    key = await store.store_opaque_object(
        namespace="browser_profiles_acct_1",
        data=b"encrypted-profile-bundle",
        filename="prof_abc.tar.gz.enc",
        content_type="application/octet-stream",
    )

    assert key.startswith("browser_profiles_acct_1/")
    assert await store.get_opaque_object(key) == b"encrypted-profile-bundle"


@pytest.mark.asyncio
async def test_get_missing_raises(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = ObjectStore(LocalStorageAdapter(str(tmp_path)))
    with pytest.raises(StorageBackendError, match="Object not found"):
        await store.get_opaque_object("browser_profiles_acct_1/file_x/missing.enc")


@pytest.mark.asyncio
async def test_rejects_unsafe_namespace_and_filename(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = ObjectStore(LocalStorageAdapter(str(tmp_path)))
    with pytest.raises(StorageBackendError):
        await store.store_opaque_object(
            namespace="bad/namespace", data=b"x", filename="f.enc"
        )
    with pytest.raises(StorageBackendError):
        await store.store_opaque_object(
            namespace="ns", data=b"x", filename="../escape.enc"
        )
