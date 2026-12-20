"""Browser profile acquire, restore, save, and release boundary (rev 4 §7).

The fenced lease + CAS save are the cross-container safety mechanism: two
containers sharing a profile_ref cannot both write. The save order is fixed —
automation already stopped, then close/flush → archive → encrypt → CAS upload.
This module owns the ORCHESTRATION; the actual store/vault/archiver are ports.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from repkate_agent_browser.contracts import (
    ProfileLease,
    ProfileSaveResult,
    ProfileSnapshotMeta,
)


class ProfileLeaseError(RuntimeError):
    """Lease could not be acquired, or a stale fencing token was used."""


class ProfileLeasePort(Protocol):
    """Backend-backed fenced lease (Redis/DB); heartbeat extends, expiry frees."""

    async def acquire(self, profile_ref: str, *, ttl_seconds: int) -> ProfileLease: ...

    async def heartbeat(self, lease: ProfileLease) -> None: ...

    async def release(self, lease: ProfileLease) -> None: ...


class ProfileArchiverPort(Protocol):
    """Archive+encrypt a profile dir (runtime-local key) → bytes + metadata."""

    async def archive(
        self, profile_dir: Path, *, profile_ref: str
    ) -> tuple[bytes, ProfileSnapshotMeta]: ...


class ProfileStorePort(Protocol):
    """Durable encrypted-profile store with compare-and-swap on version."""

    async def save(
        self,
        lease: ProfileLease,
        payload: bytes,
        meta: ProfileSnapshotMeta,
        *,
        expected_version: int,
    ) -> ProfileSaveResult: ...


class ProfileManager:
    """Acquire a fenced lease; save via the ordered close→archive→CAS path."""

    def __init__(
        self,
        *,
        lease_port: ProfileLeasePort,
        archiver: ProfileArchiverPort,
        store: ProfileStorePort,
    ) -> None:
        self._lease_port = lease_port
        self._archiver = archiver
        self._store = store

    async def acquire(self, profile_ref: str, *, ttl_seconds: int = 300) -> ProfileLease:
        return await self._lease_port.acquire(profile_ref, ttl_seconds=ttl_seconds)

    async def save(
        self,
        lease: ProfileLease,
        profile_dir: Path,
        *,
        browser_closed: bool,
    ) -> ProfileSaveResult:
        """Archive → encrypt → CAS upload. Requires the browser already closed."""
        if not browser_closed:
            raise ProfileLeaseError("close the browser context before saving its profile")
        payload, meta = await self._archiver.archive(profile_dir, profile_ref=lease.profile_ref)
        return await self._store.save(
            lease, payload, meta, expected_version=lease.version
        )

    async def release(self, lease: ProfileLease) -> None:
        await self._lease_port.release(lease)


__all__ = [
    "ProfileArchiverPort",
    "ProfileLeaseError",
    "ProfileLeasePort",
    "ProfileManager",
    "ProfileStorePort",
]
