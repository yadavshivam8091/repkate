"""Connect service — guided login sessions; captures credentials via CredentialsService."""

from __future__ import annotations

import base64
import binascii
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseService
from repkate_backend.modules.integration_service.vault import (
    CredentialCreate,
)

from .guided_login_exceptions import (
    ConnectSessionExpiredError,
    ConnectSessionNotFoundError,
)
from .guided_login_models import (
    ConnectSession,
    SessionStatus,
)
from .guided_login_repository import (
    ConnectRepository,
)
from .guided_login_schemas import (
    BrowserProfileLeaseOut,
    BrowserProfileSavedOut,
    BrowserProfileSnapshotIn,
    ConnectSessionComplete,
    ConnectSessionCreate,
    ConnectSessionOut,
    GuidedLoginProfileCompleteIn,
    GuidedLoginSetupCommandOut,
    GuidedLoginTakeoverOut,
    ProfileOut,
)

if TYPE_CHECKING:
    from repkate_backend.modules.integration_service.storage import (
        ObjectStore,
    )
    from repkate_backend.modules.integration_service.vault import (
        CredentialsService,
    )

_SESSION_TTL_MINUTES = 30
_PROFILE_BUNDLE_CONTENT_TYPE = "application/vnd.repkate.browser-profile+tar+gzip+encrypted"


class ConnectService(BaseService):
    """Guided-login session lifecycle + credential capture."""

    def __init__(
        self,
        repository: ConnectRepository,
        credentials: CredentialsService,
        storage: ObjectStore,
    ) -> None:
        self._repository = repository
        self._credentials = credentials
        self._storage = storage

    async def start_session(self, account_id: str, req: ConnectSessionCreate) -> ConnectSessionOut:
        session_id = new_id("connect_session")
        token = secrets.token_urlsafe(32)
        expires_at = datetime.now(UTC) + timedelta(minutes=_SESSION_TTL_MINUTES)

        cs = await self._repository.create_session(
            id=session_id,
            account_id=account_id,
            portal_name=req.portal_name,
            credential_name=req.credential_name,
            session_token=token,
            expires_at=expires_at,
        )
        return ConnectSessionOut.model_validate(cs)

    async def get_session(self, session_id: str, account_id: str) -> ConnectSessionOut:
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        return ConnectSessionOut.model_validate(cs)

    async def list_sessions(self, account_id: str) -> list[ConnectSessionOut]:
        sessions = await self._repository.list_for_account(account_id)
        return [ConnectSessionOut.model_validate(s) for s in sessions]

    async def list_pending_sessions(self, account_id: str) -> list[ConnectSessionOut]:
        """Return pending sessions for the runtime to discover and claim."""
        sessions = await self._repository.list_pending_for_account(account_id)
        return [ConnectSessionOut.model_validate(s) for s in sessions]

    async def claim_session(self, session_id: str, account_id: str) -> ConnectSessionOut:
        """Atomically claim a pending session (pending → active) for runtime execution."""
        cs = await self._repository.claim_session(session_id, account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(
                f"Session '{session_id}' not found or already claimed"
            )
        return ConnectSessionOut.model_validate(cs)

    async def list_profiles(self, account_id: str) -> list[ProfileOut]:
        sessions = await self._repository.list_for_account(account_id)
        return [
            ProfileOut(
                id=s.id,
                portal_name=s.portal_name,
                profile_ref=s.profile_ref,
                credential_id=s.credential_id,
                created_at=s.created_at,
            )
            for s in sessions
            if s.status == SessionStatus.completed and s.profile_ref is not None
        ]

    async def complete_session(
        self,
        session_id: str,
        account_id: str,
        payload: ConnectSessionComplete,
    ) -> ConnectSessionOut:
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        self._assert_active(cs.expires_at, cs.status)

        cred = await self._credentials.store(
            account_id,
            CredentialCreate(
                name=cs.credential_name,
                credential_type="portal",  # type: ignore[arg-type]
                secret=payload.secret,
            ),
        )

        updated = await self._repository.set_status(
            session_id,
            SessionStatus.completed,
            credential_id=cred.id,
        )
        if updated is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        return ConnectSessionOut.model_validate(updated)

    async def runtime_setup_command(
        self,
        session_id: str,
        account_id: str,
        *,
        workspace_root: str,
    ) -> GuidedLoginSetupCommandOut:
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        self._assert_active(cs.expires_at, cs.status)
        workspace_path = (
            f"{workspace_root.rstrip('/')}/{account_id}/guided-login/{session_id}"
        )
        return GuidedLoginSetupCommandOut(
            command_id=f"guided-login-setup:{session_id}",
            account_id=account_id,
            session_id=session_id,
            portal_name=cs.portal_name,
            profile_ref=cs.profile_ref,
            workspace_path=workspace_path,
            profile_dir=f"{workspace_path}/profile",
            manual_takeover={"enabled": True, "startMode": "on_demand"},
            expires_at=cs.expires_at,
        )

    async def runtime_start_takeover(
        self,
        session_id: str,
        account_id: str,
    ) -> GuidedLoginTakeoverOut:
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        self._assert_active(cs.expires_at, cs.status)
        updated: ConnectSession | None = cs
        if not (cs.status == SessionStatus.active and cs.takeover_started_at is not None):
            updated = await self._repository.mark_takeover_started(
                session_id,
                started_at=datetime.now(UTC),
            )
            if updated is None:
                raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        if updated is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        return GuidedLoginTakeoverOut(
            session_id=updated.id,
            status=updated.status,
            takeover_started_at=updated.takeover_started_at,
            takeover_closed_at=updated.takeover_closed_at,
            expires_at=updated.expires_at,
        )

    async def complete_takeover(
        self,
        session_id: str,
        account_id: str,
    ) -> ConnectSessionOut:
        """Mark the user-facing manual takeover as complete.

        This is intentionally separate from profile completion. User/API code
        can only signal that login/OTP/CAPTCHA is done; the runtime still owns
        browser profile packaging, encryption, and upload.
        """
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        self._assert_active(cs.expires_at, cs.status)
        if cs.takeover_started_at is None:
            raise ConnectSessionExpiredError("Manual takeover has not started")
        if cs.takeover_closed_at is not None:
            return ConnectSessionOut.model_validate(cs)

        updated = await self._repository.mark_takeover_completed(
            session_id,
            closed_at=datetime.now(UTC),
        )
        if updated is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        return ConnectSessionOut.model_validate(updated)

    async def runtime_takeover_status(
        self,
        session_id: str,
        account_id: str,
    ) -> GuidedLoginTakeoverOut:
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        if cs.status in (SessionStatus.failed, SessionStatus.expired):
            return self._takeover_out(cs)
        if isinstance(cs.expires_at, datetime) and datetime.now(UTC) > cs.expires_at:
            await self._repository.set_status(session_id, SessionStatus.expired)
            cs.status = SessionStatus.expired
        return self._takeover_out(cs)

    async def runtime_complete_profile(
        self,
        session_id: str,
        account_id: str,
        payload: GuidedLoginProfileCompleteIn,
    ) -> BrowserProfileSavedOut:
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        if cs.status == SessionStatus.completed and cs.profile_ref is not None:
            return self._saved_out(cs)
        self._assert_active(cs.expires_at, cs.status)
        if cs.takeover_started_at is not None and cs.takeover_closed_at is None:
            raise ConnectSessionExpiredError("Manual takeover is not complete")
        encrypted_bundle = self._decode_encrypted_bundle(payload.encrypted_bundle_b64)
        checksum_sha256 = hashlib.sha256(encrypted_bundle).hexdigest()
        if not secrets.compare_digest(checksum_sha256, payload.checksum_sha256.lower()):
            raise ValueError("Encrypted profile checksum mismatch")

        profile_ref = cs.profile_ref or new_id("browser_profile_ref")
        storage_key = await self._storage.store_opaque_object(
            namespace=f"browser_profiles_{account_id}",
            data=encrypted_bundle,
            filename=f"{profile_ref}.tar.gz.enc",
            content_type=_PROFILE_BUNDLE_CONTENT_TYPE,
        )
        updated = await self._repository.save_profile_metadata(
            session_id,
            profile_ref=profile_ref,
            storage_key=storage_key,
            checksum_sha256=checksum_sha256,
            size_bytes=len(encrypted_bundle),
            key_version=payload.key_version,
            completed_at=datetime.now(UTC),
        )
        if updated is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        return self._saved_out(updated)

    async def runtime_lease_profile(
        self,
        profile_ref: str,
        account_id: str,
    ) -> BrowserProfileLeaseOut:
        cs = await self._repository.get_by_profile_ref(profile_ref, account_id=account_id)
        if (
            cs is None
            or cs.status != SessionStatus.completed
            or cs.profile_storage_key is None
            or cs.profile_checksum_sha256 is None
            or cs.profile_size_bytes is None
            or cs.profile_key_version is None
        ):
            raise ConnectSessionNotFoundError(f"Profile '{profile_ref}' not found")
        encrypted_bundle = await self._storage.get_opaque_object(cs.profile_storage_key)
        checksum_sha256 = hashlib.sha256(encrypted_bundle).hexdigest()
        if not secrets.compare_digest(checksum_sha256, cs.profile_checksum_sha256):
            raise ValueError("Stored encrypted profile checksum mismatch")
        return BrowserProfileLeaseOut(
            profile_ref=profile_ref,
            account_id=account_id,
            encrypted_bundle_b64=base64.b64encode(encrypted_bundle).decode("ascii"),
            checksum_sha256=checksum_sha256,
            size_bytes=len(encrypted_bundle),
            key_version=cs.profile_key_version,
        )

    async def runtime_save_profile_snapshot(
        self,
        profile_ref: str,
        account_id: str,
        payload: BrowserProfileSnapshotIn,
    ) -> BrowserProfileLeaseOut:
        if not payload.encrypted:
            raise ValueError("Browser profile snapshots must be encrypted")
        encrypted_bundle = self._decode_encrypted_bundle(payload.encrypted_blob_b64)
        checksum_sha256 = hashlib.sha256(encrypted_bundle).hexdigest()
        if not secrets.compare_digest(checksum_sha256, payload.sha256.lower()):
            raise ValueError("Encrypted profile checksum mismatch")
        if len(encrypted_bundle) != payload.size:
            raise ValueError("Encrypted profile size mismatch")
        storage_key = await self._storage.store_opaque_object(
            namespace=f"browser_profiles_{account_id}",
            data=encrypted_bundle,
            filename=f"{profile_ref}.tar.gz.enc",
            content_type=_PROFILE_BUNDLE_CONTENT_TYPE,
        )
        saved = await self._repository.save_profile_snapshot(
            profile_ref, account_id, storage_key=storage_key, checksum_sha256=checksum_sha256,
            size_bytes=len(encrypted_bundle), key_version=payload.key_version,
        )
        if saved is None:
            raise ConnectSessionNotFoundError(f"Profile '{profile_ref}' not found")
        return BrowserProfileLeaseOut(
            profile_ref=profile_ref, account_id=account_id,
            encrypted_bundle_b64=base64.b64encode(encrypted_bundle).decode("ascii"),
            checksum_sha256=checksum_sha256, size_bytes=len(encrypted_bundle),
            key_version=payload.key_version,
        )

    async def fail_session(
        self, session_id: str, account_id: str, reason: str
    ) -> ConnectSessionOut:
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        updated = await self._repository.set_status(
            session_id,
            SessionStatus.failed,
            error_message=reason,
        )
        if updated is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        return ConnectSessionOut.model_validate(updated)

    async def expire_session(self, session_id: str, account_id: str) -> None:
        cs = await self._repository.get_session(session_id, account_id=account_id)
        if cs is None:
            raise ConnectSessionNotFoundError(f"Session '{session_id}' not found")
        await self._repository.set_status(session_id, SessionStatus.expired)

    # ------------------------------------------------------------------

    @staticmethod
    def _takeover_out(cs: ConnectSession) -> GuidedLoginTakeoverOut:
        return GuidedLoginTakeoverOut(
            session_id=str(cs.id),
            status=cs.status,
            takeover_started_at=cs.takeover_started_at,
            takeover_closed_at=cs.takeover_closed_at,
            expires_at=cs.expires_at,
        )

    @staticmethod
    def _assert_active(expires_at: object, status: SessionStatus) -> None:
        if status not in (SessionStatus.pending, SessionStatus.active):
            raise ConnectSessionExpiredError(f"Session is not active (status={status.value!r})")
        if isinstance(expires_at, datetime) and datetime.now(UTC) > expires_at:
            raise ConnectSessionExpiredError("Session token has expired")

    @staticmethod
    def _decode_encrypted_bundle(value: str) -> bytes:
        try:
            decoded = base64.b64decode(value.encode("ascii"), validate=True)
        except (binascii.Error, UnicodeEncodeError) as exc:
            raise ValueError("Encrypted profile bundle must be base64") from exc
        if not decoded:
            raise ValueError("Encrypted profile bundle cannot be empty")
        return decoded

    @staticmethod
    def _saved_out(cs: ConnectSession) -> BrowserProfileSavedOut:
        profile_ref = cs.profile_ref
        checksum_sha256 = cs.profile_checksum_sha256
        size_bytes = cs.profile_size_bytes
        key_version = cs.profile_key_version
        if (
            not isinstance(profile_ref, str)
            or not isinstance(checksum_sha256, str)
            or not isinstance(size_bytes, int)
            or not isinstance(key_version, str)
        ):
            raise ValueError("Completed guided-login session is missing profile metadata")
        return BrowserProfileSavedOut(
            profile_ref=profile_ref,
            session_id=str(cs.id),
            status=cs.status,
            checksum_sha256=checksum_sha256,
            size_bytes=size_bytes,
            key_version=key_version,
        )
