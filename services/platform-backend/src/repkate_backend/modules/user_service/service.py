"""Auth service — authentication and registration business logic."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

import httpx
from authlib.integrations.httpx_client import AsyncOAuth2Client
from jose import JWTError
from jose import jwt as jose_jwt
from joserfc import jwk as joserfc_jwk
from joserfc import jwt as joserfc_jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher

from repkate_backend.common import pii_crypto
from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import log_method

from .constants import OAUTH_PROVIDER_CONFIGS
from .exceptions import (
    AccountAlreadyExistsError,
    AccountInactiveError,
    AccountMembershipConflictError,
    AccountNotFoundError,
    EmailNotVerifiedError,
    InvalidCredentialsError,
    InvitationEmailMismatchError,
    InvitationNotFoundError,
    InvitationRateLimitError,
    InvitationUnavailableError,
    MembershipInactiveError,
    OAuthProviderError,
    OAuthProviderNotConfiguredError,
    PermissionDeniedError,
    TokenExpiredError,
    TokenInvalidError,
    UserInactiveError,
    UserNotFoundError,
)
from .models import (
    AccountStatus,
    AccountType,
    InvitationStatus,
    MemberRole,
    Membership,
    MembershipStatus,
    OAuthProvider,
    OwnershipRecoveryStatus,
    PlatformRole,
    User,
)
from .repository import AuthRepository

if TYPE_CHECKING:
    from .access_models import Role
from .schemas import (
    AccountDeletionOut,
    AccountOut,
    AccountUpdate,
    AuthMetadataOut,
    EmailVerificationConfirmOut,
    EmailVerificationConfirmRequest,
    EmailVerificationStartOut,
    EmailVerificationStartRequest,
    InvitationAcceptRequest,
    InvitationCleanupOut,
    InvitationCreate,
    InvitationCreatedOut,
    InvitationResendRequest,
    InvitationResolveOut,
    MemberDirectoryOut,
    MemberOut,
    MembershipOut,
    MembersRemovedOut,
    MemberUpdateRequest,
    MeOut,
    MetadataOptionOut,
    NotificationPrefsOut,
    NotificationPrefsUpdate,
    OAuthAuthorizeResponse,
    OwnershipRecoveryAccept,
    OwnershipRecoveryCreate,
    OwnershipRecoveryCreatedOut,
    PasswordChangeRequest,
    PasswordResetConfirmRequest,
    PasswordResetStartOut,
    PasswordResetStartRequest,
    PermissionOut,
    PlatformMembershipOut,
    RegisterRequest,
    RoleCreateRequest,
    RoleOut,
    TokenPair,
    UserProfileOut,
    UserProfileUpdate,
)

if TYPE_CHECKING:
    from repkate_backend.core.config import Settings


INVITATION_RESEND_COOLDOWN = timedelta(minutes=15)
INVITATION_SCRUB_RETENTION = timedelta(days=90)
EMAIL_VERIFICATION_CHALLENGE_TTL = timedelta(minutes=15)
EMAIL_VERIFICATION_REGISTRATION_TTL = timedelta(minutes=30)
# Shorter than the 15-minute verification window: a reset code grants control
# of an EXISTING account, so it should live no longer than it has to.
PASSWORD_RESET_CHALLENGE_TTL = timedelta(minutes=10)


def _role_id_from_membership(row: Membership) -> str:
    assignments = getattr(row, "role_assignments", [])
    if assignments:
        return str(assignments[0].role_id)
    return ""


def _role_key_from_membership(row: Membership) -> str:
    assignments = getattr(row, "role_assignments", [])
    if not assignments:
        return "member"
    role = getattr(assignments[0], "role", None)
    return str(getattr(role, "key", "custom"))


def _membership_out(row: Membership) -> MembershipOut:
    return MembershipOut(
        id=str(row.id),
        account_id=str(row.account_id),
        user_id=str(row.user_id),
        role_id=_role_id_from_membership(row),
        role_key=_role_key_from_membership(row),
        status=row.status,
        joined_at=row.joined_at,
    )


def _role_metadata_out(row: Role) -> MetadataOptionOut:
    return MetadataOptionOut(
        value=str(row.id),
        label=str(row.name),
        description=str(row.description),
        key=str(row.key),
    )


def _role_out(row: Role) -> RoleOut:
    return RoleOut(
        id=str(row.id),
        key=str(row.key),
        name=str(row.name),
        description=str(row.description),
        is_system=bool(row.is_system),
        is_editable=bool(row.is_editable),
        sort_order=int(getattr(row, "sort_order", 1000)),
        permission_keys=[
            str(link.permission.key)
            for link in getattr(row, "permission_links", [])
            if getattr(link, "permission", None) is not None
        ],
    )


def _custom_role_key(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"custom:{slug or 'role'}"[:120]


def _ensure_account_active(account: object | None) -> None:
    if account is None:
        return
    status = getattr(account, "status", AccountStatus.active)
    if status != AccountStatus.active:
        raise AccountInactiveError("This account is not active")


class AuthService(BaseService):
    """Authentication and user-management logic."""

    def __init__(self, repository: AuthRepository, settings: Settings) -> None:
        self._repo = repository
        self._settings = settings
        # New passwords use Argon2id. Bcrypt remains verification-only so any
        # hashes created before this migration continue to authenticate.
        self._pwd = PasswordHash((Argon2Hasher(), BcryptHasher()))

    async def get_auth_metadata(self, account_id: str | None = None) -> AuthMetadataOut:
        roles = [
            _role_metadata_out(row)
            for row in await self._repo.list_available_roles(account_id)
        ]
        return AuthMetadataOut(
            account_types=[
                MetadataOptionOut(value="individual", label="Individual"),
                MetadataOptionOut(value="organization", label="Organization"),
            ],
            member_roles=roles,
            invitation_roles=[role for role in roles if role.key != "owner"],
            membership_statuses=[
                MetadataOptionOut(value="invited", label="Invited"),
                MetadataOptionOut(value="active", label="Active"),
                MetadataOptionOut(value="suspended", label="Suspended"),
            ],
        )

    async def list_permissions(self) -> list[PermissionOut]:
        return [PermissionOut.model_validate(row) for row in await self._repo.list_permissions()]

    async def list_roles(self, account_id: str) -> list[RoleOut]:
        return [
            _role_out(row)
            for row in await self._repo.list_roles_with_permissions(account_id)
        ]

    @log_method(level="info")
    async def create_custom_role(
        self,
        account_id: str,
        actor_user_id: str,
        body: RoleCreateRequest,
    ) -> RoleOut:
        permission_keys = sorted({*body.permission_keys, "profile:login"})
        permissions = await self._repo.get_permissions_by_keys(permission_keys)
        found_keys = {permission.key for permission in permissions}
        missing_keys = set(permission_keys) - found_keys
        if missing_keys:
            raise AccountMembershipConflictError("One or more permissions are not available")

        base_key = _custom_role_key(body.name)
        key = base_key
        suffix = 2
        while await self._repo.role_key_exists(account_id, key):
            key = f"{base_key[:112]}-{suffix}"
            suffix += 1

        role = await self._repo.create_custom_role(
            account_id=account_id,
            key=key,
            name=body.name,
            description=body.description,
            permission_ids=[permission.id for permission in permissions],
            created_by_user_id=actor_user_id,
        )
        await self._repo.record_audit_event(
            account_id=account_id,
            actor_user_id=actor_user_id,
            action="role.created",
            target_type="role",
            target_id=role.id,
            details={"role_key": role.key},
        )
        return _role_out(role)

    # ------------------------------------------------------------------
    # Email / password registration
    # ------------------------------------------------------------------

    @log_method(level="info")
    async def register(self, data: RegisterRequest) -> TokenPair:
        """Create a new account + user, return a fresh token pair."""
        if await self._repo.get_account_by_email(data.email):
            raise AccountAlreadyExistsError(f"An account with email '{data.email}' already exists")
        self._verify_email_registration_token(data.email, data.email_verification_token)

        account_id = new_id("account")
        user_id = new_id("user")

        account_kwargs: dict[str, Any] = {
            "id": account_id,
            "account_type": data.account_type,
            "email": data.email,
            "phone": data.phone,
            "country": data.country,
            "is_email_verified": True,
            "terms_accepted_at": datetime.now(UTC) if data.terms_accepted else None,
            "company_name": data.company_name,
            "company_size": data.company_size,
            "gst_number": data.gst_number,
        }
        user_kwargs: dict[str, Any] = {
            "id": user_id,
            "email": data.email,
            "password_hash": self._hash_password(data.password),
            "is_active": True,
        }

        profile_kwargs: dict[str, Any] = {
            "id": new_id("user_profile"),
            "user_id": user_id,
            "first_name": data.first_name,
            "last_name": data.last_name,
            "phone": data.phone,
            "timezone": "UTC",
        }

        _, user = await self._repo.create_account_with_user(
            account_kwargs, user_kwargs, profile_kwargs=profile_kwargs
        )
        return await self._issue_token_pair(user)

    @log_method(level="info")
    async def start_email_verification(
        self, data: EmailVerificationStartRequest
    ) -> tuple[EmailVerificationStartOut, str]:
        if await self._repo.get_account_by_email(data.email):
            raise AccountAlreadyExistsError(f"An account with email '{data.email}' already exists")

        code = f"{secrets.randbelow(1_000_000):06d}"
        expires_at = datetime.now(UTC) + EMAIL_VERIFICATION_CHALLENGE_TTL
        return (
            EmailVerificationStartOut(
                verification_token=self._create_email_verification_challenge(
                    data.email, code, expires_at
                ),
                expires_at=expires_at,
            ),
            code,
        )

    @log_method(level="info")
    async def confirm_email_verification(
        self, data: EmailVerificationConfirmRequest
    ) -> EmailVerificationConfirmOut:
        self._verify_email_verification_challenge(
            data.email, data.code, data.verification_token
        )
        return EmailVerificationConfirmOut(
            registration_token=self._create_email_registration_token(data.email)
        )

    # ------------------------------------------------------------------
    # Password reset
    # ------------------------------------------------------------------

    @log_method(level="info")
    async def start_password_reset(
        self, data: PasswordResetStartRequest
    ) -> tuple[PasswordResetStartOut, str | None]:
        """Begin a reset. Returns the challenge and the code to email, if any.

        Deliberately returns a well-formed challenge for an UNKNOWN email too,
        with `code=None` so nothing is sent. Short-circuiting on "no such user"
        turns this endpoint into an account-enumeration oracle: the caller
        would learn which addresses are registered by watching for the error.
        The confirm step rejects the challenge anyway, so an attacker gains a
        round-trip and nothing else.

        Social-login users (`password_hash is None`) are treated the same way —
        we neither confirm the account exists nor let a reset graft a password
        onto an account that deliberately has none.
        """
        user = await self._repo.get_user_by_email(data.email)
        deliverable = user is not None and user.password_hash is not None and user.is_active

        code = f"{secrets.randbelow(1_000_000):06d}"
        expires_at = datetime.now(UTC) + PASSWORD_RESET_CHALLENGE_TTL
        return (
            PasswordResetStartOut(
                reset_token=self._create_password_reset_challenge(
                    data.email, code, expires_at, deliverable=deliverable
                ),
                expires_at=expires_at,
            ),
            code if deliverable else None,
        )

    @log_method(level="info")
    async def confirm_password_reset(self, data: PasswordResetConfirmRequest) -> None:
        self._verify_password_reset_challenge(data.email, data.code, data.reset_token)

        user = await self._repo.get_user_by_email(data.email)
        if not user or not user.password_hash or not user.is_active:
            # Only reachable via a challenge minted with deliverable=False,
            # or an account changed since. Same generic error either way.
            raise InvalidCredentialsError("Invalid or expired reset code")

        await self._repo.set_user_password_hash(user.id, self._hash_password(data.new_password))
        # A reset is a credential change: every existing session must die, or a
        # user resetting BECAUSE they were compromised leaves the attacker's
        # refresh token working.
        await self._repo.revoke_all_user_refresh_tokens(user.id)

    # ------------------------------------------------------------------
    # Email / password login
    # ------------------------------------------------------------------

    @log_method(level="info")
    async def login_with_password(self, email: str, password: str) -> TokenPair:
        user = await self._repo.get_user_by_email(email)
        if not user:
            # Use a generic message to avoid user enumeration
            raise InvalidCredentialsError("Invalid email or password")

        if not user.password_hash:
            raise InvalidCredentialsError(
                "This account was created with social login. "
                "Please sign in with Google, Microsoft, or Apple."
            )

        if not self._verify_password(password, user.password_hash):
            raise InvalidCredentialsError("Invalid email or password")

        if not user.is_active:
            raise UserInactiveError("Your account has been deactivated. Please contact support.")

        return await self._issue_token_pair(user)

    # ------------------------------------------------------------------
    # Token refresh
    # ------------------------------------------------------------------

    @log_method(level="info")
    async def refresh_tokens(self, raw_refresh_token: str) -> TokenPair:
        """Rotate refresh token: revoke the old one, issue a new pair."""
        token_hash = self._hash_refresh_token(raw_refresh_token)
        stored = await self._repo.get_refresh_token_by_hash(token_hash)

        if not stored:
            raise TokenInvalidError("Refresh token not found or already used")

        now = datetime.now(UTC)
        expires = stored.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        if expires < now:
            raise TokenExpiredError("Refresh token has expired. Please log in again.")

        if stored.revoked_at is not None:
            # Concurrent-refresh grace: browsers fire several requests at once near
            # access-token expiry, each refreshing with the SAME token. The first
            # rotation revokes it; without a grace window the rest would be forced to
            # log out. A token revoked moments ago belongs to a legitimate holder
            # mid-rotation, so reissue instead of rejecting. True reuse (a token
            # revoked long ago) still fails.
            revoked = stored.revoked_at
            if revoked.tzinfo is None:
                revoked = revoked.replace(tzinfo=UTC)
            grace = timedelta(seconds=self._settings.refresh_token_reuse_grace_seconds)
            if now - revoked > grace:
                raise TokenInvalidError("Refresh token has been revoked")
        else:
            # First use of this token — rotate it (single-use).
            await self._repo.revoke_refresh_token(stored.id)

        user = await self._repo.get_user_by_id(stored.user_id)
        if not user or not user.is_active:
            raise InvalidCredentialsError("User account not found or inactive")

        return await self._issue_token_pair(user)

    # ------------------------------------------------------------------
    # Logout
    # ------------------------------------------------------------------

    @log_method(level="info")
    async def logout(self, raw_refresh_token: str) -> None:
        """Revoke the refresh token (access token expires naturally)."""
        token_hash = self._hash_refresh_token(raw_refresh_token)
        stored = await self._repo.get_refresh_token_by_hash(token_hash)
        if stored and stored.revoked_at is None:
            await self._repo.revoke_refresh_token(stored.id)

    # ------------------------------------------------------------------
    # Current user
    # ------------------------------------------------------------------

    async def get_me(self, user_id: str) -> MeOut:
        user = await self._repo.get_user_by_id(
            user_id, load_account=True, load_profile=True
        )
        if not user:
            raise UserNotFoundError("User not found")
        membership = next(
            (row for row in user.memberships if row.status == MembershipStatus.active), None
        )
        if membership is None:
            raise MembershipInactiveError("User has no active account membership")
        if user.profile is None:
            raise UserNotFoundError("User profile not found")
        _ensure_account_active(membership.account)
        platform_role = await self._repo.get_active_platform_role(user_id)
        return MeOut(
            id=user.id,
            email=user.email,
            is_active=user.is_active,
            account=AccountOut.model_validate(membership.account),
            profile=UserProfileOut.model_validate(user.profile),
            membership=_membership_out(membership),
            created_at=user.created_at,
            platform_role=platform_role.value if platform_role else None,
        )

    async def get_active_membership(self, user_id: str, account_id: str) -> Any:
        membership = await self._repo.get_membership(
            user_id, account_id=account_id, active_only=True, load_account=True
        )
        if membership is None:
            raise MembershipInactiveError("User has no active membership for this account")
        _ensure_account_active(membership.account)
        return membership

    async def list_membership_permission_keys(self, membership_id: str) -> frozenset[str]:
        return await self._repo.list_membership_permission_keys(membership_id)

    @log_method(level="info")
    async def update_profile(
        self, user_id: str, body: UserProfileUpdate
    ) -> UserProfileOut:
        updates = body.model_dump(exclude_none=True)
        user = await self._repo.get_user_by_id(user_id, load_profile=True)
        if user is None or user.profile is None:
            raise UserNotFoundError("User profile not found")
        if not updates:
            return UserProfileOut.model_validate(user.profile)
        profile = await self._repo.update_profile(user_id, **updates)
        if profile is None:
            raise UserNotFoundError("User profile not found")
        return UserProfileOut.model_validate(profile)

    async def change_password(self, user_id: str, body: PasswordChangeRequest) -> None:
        """Change the password of a signed-in user.

        The current password is verified even though the session already proves
        identity: a stolen session should not be enough to lock the real owner
        out of their account.
        """
        user = await self._repo.get_user_by_id(user_id)
        if user is None:
            raise UserNotFoundError("User not found")
        if not user.password_hash or not self._verify_password(
            body.current_password, user.password_hash
        ):
            raise InvalidCredentialsError("Current password is incorrect")
        await self._repo.set_user_password_hash(
            user.id, self._hash_password(body.new_password)
        )

    async def update_account(self, account_id: str, body: AccountUpdate) -> AccountOut:
        """Edit the workspace's own fields.

        `exclude_unset` rather than `exclude_none`: clearing a GST number is a
        legitimate edit, and `exclude_none` would make it impossible to express.
        """
        updates = body.model_dump(exclude_unset=True)
        account = await self._repo.get_account_by_id(account_id)
        if account is None:
            raise AccountNotFoundError("Account not found")
        if not updates:
            return AccountOut.model_validate(account)
        updated = await self._repo.update_account(account_id, **updates)
        if updated is None:
            raise AccountNotFoundError("Account not found")
        return AccountOut.model_validate(updated)

    async def request_account_deletion(
        self, account_id: str, user_id: str
    ) -> AccountDeletionOut:
        """Mark the account for deletion — a REQUEST, not a delete.

        Nothing is destroyed here: the row is flagged and stamped so a reversible
        grace window exists and an operator (or a later job) does the actual
        removal. An endpoint that irreversibly wipes an account on one HTTP call
        is not something this should own.
        """
        account = await self._repo.get_account_by_id(account_id)
        if account is None:
            raise AccountNotFoundError("Account not found")
        updated = await self._repo.update_account(
            account_id,
            status=AccountStatus.deletion_requested,
            deletion_requested_at=datetime.now(UTC),
            deletion_requested_by_user_id=user_id,
        )
        if updated is None:
            raise AccountNotFoundError("Account not found")
        return AccountDeletionOut.model_validate(updated)

    async def cancel_account_deletion(self, account_id: str) -> AccountDeletionOut:
        """Undo a deletion request while the account is still in the window."""
        account = await self._repo.get_account_by_id(account_id)
        if account is None:
            raise AccountNotFoundError("Account not found")
        if account.status != AccountStatus.deletion_requested:
            return AccountDeletionOut.model_validate(account)
        updated = await self._repo.update_account(
            account_id,
            status=AccountStatus.active,
            deletion_requested_at=None,
            deletion_requested_by_user_id=None,
        )
        if updated is None:
            raise AccountNotFoundError("Account not found")
        return AccountDeletionOut.model_validate(updated)

    async def remove_non_owner_members(
        self, account_id: str, actor_user_id: str
    ) -> MembersRemovedOut:
        """Revoke access for everyone except owners and the caller."""
        removed = await self._repo.suspend_non_owner_memberships(
            account_id, actor_user_id=actor_user_id
        )
        return MembersRemovedOut(removed=removed)

    async def get_notification_prefs(self, account_id: str) -> NotificationPrefsOut:
        row = await self._repo.get_notification_prefs(account_id)
        if row is None:
            return NotificationPrefsOut()
        return NotificationPrefsOut(
            whatsapp_alerts=row.whatsapp_alerts,
            email_digest=row.email_digest,
            run_failure_alerts=row.run_failure_alerts,
            input_required_alerts=row.input_required_alerts,
        )

    async def update_notification_prefs(
        self, account_id: str, body: NotificationPrefsUpdate
    ) -> NotificationPrefsOut:
        existing = await self._repo.get_notification_prefs(account_id)
        updates = body.model_dump(exclude_none=True)
        current = {
            "whatsapp_alerts": existing.whatsapp_alerts if existing else False,
            "email_digest": existing.email_digest if existing else False,
            "run_failure_alerts": existing.run_failure_alerts if existing else True,
            "input_required_alerts": existing.input_required_alerts if existing else True,
        }
        current.update(updates)
        row = await self._repo.upsert_notification_prefs(account_id, **current)
        return NotificationPrefsOut(
            whatsapp_alerts=row.whatsapp_alerts,
            email_digest=row.email_digest,
            run_failure_alerts=row.run_failure_alerts,
            input_required_alerts=row.input_required_alerts,
        )

    @log_method(level="info")
    async def create_invitation(
        self,
        account_id: str,
        invited_by_user_id: str,
        body: InvitationCreate,
    ) -> InvitationCreatedOut:
        if await self._repo.get_user_by_email(body.email):
            raise AccountMembershipConflictError(
                "This email already belongs to an account in single-account V1"
            )
        role_id = body.role_id or await self._repo.get_system_role_id("member")
        role_key = await self._repo.get_role_key(role_id, account_id=account_id)
        if role_key is None:
            raise AccountMembershipConflictError("Role is not available for this account")
        if role_key == "owner":
            raise AccountMembershipConflictError("Owner invitations are not allowed")
        await self._repo.revoke_pending_invitations(account_id, body.email)
        raw_token = secrets.token_urlsafe(48)
        expires_at = datetime.now(UTC) + timedelta(days=7)
        row = await self._repo.create_invitation(
            id=new_id("account_invitation"),
            account_id=account_id,
            email=body.email,
            role_id=role_id,
            token_hash=self._hash_refresh_token(raw_token),
            status=InvitationStatus.pending,
            invited_by_user_id=invited_by_user_id,
            expires_at=expires_at,
        )
        await self._repo.record_audit_event(
            account_id=account_id,
            actor_user_id=invited_by_user_id,
            action="invitation.created",
            target_type="account_invitation",
            target_id=row.id,
            details={"email_hash": row.email_hash, "role_id": row.role_id},
        )
        return InvitationCreatedOut(
            id=row.id,
            email=row.email,
            role_id=row.role_id,
            expires_at=row.expires_at,
            invitation_token=raw_token,
        )

    async def resolve_invitation(self, raw_token: str) -> InvitationResolveOut:
        row = await self._repo.get_invitation_by_hash(
            self._hash_refresh_token(raw_token), load_account=True
        )
        self._validate_invitation(row)
        assert row is not None
        return InvitationResolveOut(
            invitation_id=row.id,
            account_id=row.account_id,
            organization_name=row.account.company_name or row.account.email,
            email=row.email,
            role_id=row.role_id,
            expires_at=row.expires_at,
        )

    @log_method(level="info")
    async def accept_invitation(self, body: InvitationAcceptRequest, raw_token: str) -> TokenPair:
        row = await self._repo.get_invitation_by_hash(self._hash_refresh_token(raw_token))
        self._validate_invitation(row)
        assert row is not None
        if await self._repo.get_user_by_email(row.email):
            raise AccountMembershipConflictError(
                "This email already belongs to an account in single-account V1"
            )
        user_id = new_id("user")
        user = await self._repo.accept_invitation_with_user(
            row.id,
            {
                "id": user_id,
                "email": row.email,
                "password_hash": self._hash_password(body.password),
                "is_active": True,
            },
            {
                "id": new_id("user_profile"),
                "user_id": user_id,
                "first_name": body.first_name,
                "last_name": body.last_name,
                "timezone": "UTC",
            },
        )
        if user is None:
            raise InvitationUnavailableError("Invitation is no longer available")
        membership = await self._repo.get_membership(user.id, active_only=True)
        assert membership is not None
        await self._repo.record_audit_event(
            account_id=membership.account_id,
            actor_user_id=user.id,
            action="invitation.accepted",
            target_type="membership",
            target_id=membership.id,
        )
        return await self._issue_token_pair(user)

    @log_method(level="info")
    async def resend_invitation(
        self,
        account_id: str,
        invited_by_user_id: str,
        body: InvitationResendRequest,
    ) -> InvitationCreatedOut:
        latest = await self._repo.get_latest_invitation_for_email(account_id, body.email)
        if latest is None:
            raise InvitationNotFoundError("Invitation not found")
        created_at = latest.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        retry_at = created_at + INVITATION_RESEND_COOLDOWN
        if retry_at > datetime.now(UTC):
            raise InvitationRateLimitError(
                "Invitation was sent recently; try again later",
                details={"retry_at": retry_at.isoformat()},
            )
        return await self.create_invitation(
            account_id,
            invited_by_user_id,
            InvitationCreate(
                email=latest.email,
                role_id=latest.role_id,
            ),
        )

    async def cleanup_expired_invitations(self) -> InvitationCleanupOut:
        cutoff = datetime.now(UTC) - INVITATION_SCRUB_RETENTION
        return InvitationCleanupOut(
            scrubbed=await self._repo.scrub_expired_invitations(cutoff)
        )

    async def list_members(self, account_id: str) -> list[MemberOut]:
        return [
            MemberOut(
                membership=_membership_out(row),
                email=row.user.email,
                profile=(
                    UserProfileOut.model_validate(row.user.profile)
                    if row.user.profile is not None
                    else None
                ),
            )
            for row in await self._repo.list_memberships(account_id)
        ]

    async def list_member_directory(
        self, account_id: str, *, viewer_role_key: str
    ) -> list[MemberDirectoryOut]:
        can_view_admin_fields = viewer_role_key in {"owner", "admin"}
        rows = await self._repo.list_memberships(account_id)
        members = [
            MemberDirectoryOut(
                membership_id=row.id,
                user_id=row.user_id,
                role_id=_role_id_from_membership(row),
                role_key=_role_key_from_membership(row),
                first_name=row.user.profile.first_name if row.user.profile else None,
                last_name=row.user.profile.last_name if row.user.profile else None,
                avatar_ref=row.user.profile.avatar_ref if row.user.profile else None,
                email=row.user.email if can_view_admin_fields else None,
                status=row.status if can_view_admin_fields else None,
            )
            for row in rows
            if can_view_admin_fields or row.status == MembershipStatus.active
        ]
        if can_view_admin_fields:
            members.extend(
                MemberDirectoryOut(
                    membership_id=invitation.id,
                    user_id="",
                    role_id=invitation.role_id,
                    role_key=role.key,
                    first_name=None,
                    last_name=None,
                    avatar_ref=None,
                    email=invitation.email,
                    status=MembershipStatus.invited,
                )
                for invitation, role in await self._repo.list_pending_invitations(account_id)
            )
        return members

    @log_method(level="info")
    async def update_member(
        self,
        account_id: str,
        membership_id: str,
        body: MemberUpdateRequest,
        *,
        actor_user_id: str,
        actor_role: MemberRole,
    ) -> MembershipOut:
        existing = await self._repo.get_membership_by_id(membership_id, account_id)
        if existing is None:
            raise UserNotFoundError("Membership not found")
        if _role_key_from_membership(existing) == "owner":
            raise AccountMembershipConflictError("Owner membership cannot be changed")
        if body.status is not None:
            if body.status == MembershipStatus.invited:
                raise AccountMembershipConflictError(
                    "Membership status can only be active or suspended"
                )
            if existing.user_id == actor_user_id:
                raise AccountMembershipConflictError("You cannot change your own membership status")
            if actor_role == MemberRole.admin and _role_key_from_membership(existing) != "member":
                raise PermissionDeniedError("Admins can only change member status")
        updates = body.model_dump(exclude_none=True)
        role_id = updates.pop("role_id", None)
        if role_id is not None:
            role_key = await self._repo.get_role_key(role_id, account_id=account_id)
            if role_key is None:
                raise AccountMembershipConflictError("Role is not available for this account")
            if role_key == "owner":
                raise AccountMembershipConflictError(
                    "Ownership transfer requires the recovery flow"
                )
            await self._repo.update_membership_role(membership_id, role_id, actor_user_id)
        row = (
            await self._repo.update_membership(membership_id, account_id, **updates)
            if updates
            else await self._repo.get_membership_by_id(membership_id, account_id)
        )
        if row is None:
            raise UserNotFoundError("Membership not found")
        await self._repo.record_audit_event(
            account_id=account_id,
            actor_user_id=actor_user_id,
            action="membership.updated",
            target_type="membership",
            target_id=row.id,
            details={key: str(value) for key, value in updates.items()},
        )
        return _membership_out(row)

    async def is_platform_super_admin(self, user_id: str) -> bool:
        return await self._repo.is_platform_super_admin(user_id)

    async def get_platform_role(self, user_id: str) -> str | None:
        role = await self._repo.get_active_platform_role(user_id)
        return role.value if role else None

    async def list_platform_memberships(self) -> list[PlatformMembershipOut]:
        rows = await self._repo.list_platform_memberships()
        return [
            PlatformMembershipOut(
                user_id=membership.user_id,
                email=email,
                role=membership.role.value,
                is_active=membership.is_active,
            )
            for membership, email in rows
        ]

    @log_method(level="info")
    async def grant_platform_role(self, email: str, role: PlatformRole) -> PlatformMembershipOut:
        user = await self._repo.get_user_by_email(email)
        if user is None:
            raise UserNotFoundError(f"No user with email {email!r}")
        membership = await self._repo.grant_platform_role(user.id, role)
        return PlatformMembershipOut(
            user_id=user.id, email=user.email, role=membership.role.value,
            is_active=membership.is_active,
        )

    @log_method(level="info")
    async def revoke_platform_role(self, user_id: str) -> None:
        await self._repo.revoke_platform_role(user_id)

    @log_method(level="info")
    async def create_ownership_recovery(
        self,
        account_id: str,
        initiated_by_user_id: str,
        body: OwnershipRecoveryCreate,
    ) -> OwnershipRecoveryCreatedOut:
        target = await self._repo.get_membership_by_id(
            body.target_membership_id, account_id
        )
        if target is None or target.status != MembershipStatus.active:
            raise UserNotFoundError("Target active membership not found")
        if _role_key_from_membership(target) == "owner":
            raise AccountMembershipConflictError("Target is already the account owner")
        raw_token = secrets.token_urlsafe(48)
        expires_at = datetime.now(UTC) + timedelta(hours=24)
        row = await self._repo.create_ownership_recovery(
            id=new_id("ownership_recovery"),
            account_id=account_id,
            target_membership_id=target.id,
            initiated_by_user_id=initiated_by_user_id,
            support_ticket=body.support_ticket,
            reason=body.reason,
            token_hash=self._hash_refresh_token(raw_token),
            status=OwnershipRecoveryStatus.pending,
            expires_at=expires_at,
        )
        await self._repo.record_audit_event(
            account_id=account_id,
            actor_user_id=initiated_by_user_id,
            action="ownership_recovery.created",
            target_type="ownership_recovery",
            target_id=row.id,
            details={"support_ticket": body.support_ticket},
        )
        return OwnershipRecoveryCreatedOut(
            id=row.id,
            account_id=row.account_id,
            target_membership_id=row.target_membership_id,
            expires_at=row.expires_at,
            recovery_token=raw_token,
        )

    @log_method(level="info")
    async def accept_ownership_recovery(
        self, user_id: str, body: OwnershipRecoveryAccept
    ) -> None:
        row = await self._repo.get_ownership_recovery_by_hash(
            self._hash_refresh_token(body.token)
        )
        if row is None or row.status != OwnershipRecoveryStatus.pending:
            raise InvitationUnavailableError("Ownership recovery is not available")
        expires_at = row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            raise InvitationUnavailableError("Ownership recovery has expired")
        completed = await self._repo.complete_ownership_recovery(row.id, user_id)
        if completed is None:
            raise InvitationUnavailableError("Ownership recovery target is invalid")
        recovery, old_owner_user_id = completed
        await self._repo.revoke_all_user_refresh_tokens(old_owner_user_id)
        await self._repo.record_audit_event(
            account_id=recovery.account_id,
            actor_user_id=user_id,
            action="ownership_recovery.accepted",
            target_type="ownership_recovery",
            target_id=recovery.id,
        )

    @staticmethod
    def _validate_invitation(row: Any | None) -> None:
        if row is None:
            raise InvitationNotFoundError("Invitation not found")
        expires_at = row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if row.status != InvitationStatus.pending or expires_at <= datetime.now(UTC):
            raise InvitationUnavailableError("Invitation is expired, revoked, or consumed")

    # ------------------------------------------------------------------
    # OAuth2 — step 1: generate authorization URL
    # ------------------------------------------------------------------

    @log_method(level="info")
    def get_oauth_authorize_url(
        self, provider: str, invitation_token: str | None = None
    ) -> OAuthAuthorizeResponse:
        """Return the provider's authorization URL + a signed state token.

        Synchronous — only builds a URL, no HTTP call needed.
        """
        self._validate_provider(provider)
        client_id, _ = self._get_provider_creds(provider)
        config = OAUTH_PROVIDER_CONFIGS[provider]
        invitation_token_hash = (
            self._hash_refresh_token(invitation_token) if invitation_token else None
        )
        state = self._create_oauth_state(provider, invitation_token_hash=invitation_token_hash)

        # AsyncOAuth2Client.create_authorization_url is sync — safe without context manager
        client = AsyncOAuth2Client(
            client_id=client_id,
            scope=config["scope"],
            redirect_uri=self._settings.oauth_redirect_uri,
        )
        url, _ = client.create_authorization_url(
            config["authorize_url"],
            state=state,
            **config.get("extra_params", {}),
        )
        return OAuthAuthorizeResponse(authorization_url=url, state=state)

    # ------------------------------------------------------------------
    # OAuth2 — step 2: exchange code, login or register
    # ------------------------------------------------------------------

    @log_method(level="info")
    async def handle_oauth_callback(self, provider: str, code: str, state: str) -> TokenPair:
        """Exchange the provider's code for tokens, then login or register the user."""
        state_payload = self._verify_oauth_state(state, provider)

        config = OAUTH_PROVIDER_CONFIGS[provider]
        client_id, client_secret = self._get_provider_creds(provider)

        async with AsyncOAuth2Client(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=self._settings.oauth_redirect_uri,
        ) as client:
            await client.fetch_token(config["token_url"], code=code)
            userinfo = await self._fetch_provider_userinfo(provider, client)

        return await self._login_or_register_oauth_user(
            provider,
            userinfo,
            invitation_token_hash=state_payload.get("invite_hash"),
        )

    # ------------------------------------------------------------------
    # Mobile OTP — stub (SMS provider TBD: MSG91 / Twilio / Kaleyra)
    # ------------------------------------------------------------------

    async def send_otp(self, phone: str) -> None:
        raise NotImplementedError(
            "SMS provider not yet configured. "
            "Choose MSG91, Twilio, or Kaleyra and implement the adapter."
        )

    async def verify_otp_and_login(self, phone: str, code: str) -> TokenPair:
        raise NotImplementedError("SMS provider not yet configured")

    # ------------------------------------------------------------------
    # Internal — password
    # ------------------------------------------------------------------

    def _hash_password(self, plain: str) -> str:
        return str(self._pwd.hash(plain))

    def _verify_password(self, plain: str, hashed: str) -> bool:
        return bool(self._pwd.verify(plain, hashed))

    # ------------------------------------------------------------------
    # Internal — JWT (our own access tokens + OAuth state)
    # ------------------------------------------------------------------

    def _create_access_token(self, user_id: str, account_id: str) -> str:
        now = datetime.now(UTC)
        payload: dict[str, Any] = {
            "sub": user_id,
            "account_id": account_id,
            "type": "access",
            "iat": int(now.timestamp()),
            "exp": int(
                (now + timedelta(minutes=self._settings.access_token_expire_minutes)).timestamp()
            ),
        }
        algo = self._settings.jwt_algorithm
        return str(jose_jwt.encode(payload, self._settings.jwt_secret_key, algorithm=algo))

    def _create_oauth_state(
        self, provider: str, *, invitation_token_hash: str | None = None
    ) -> str:
        """Create a short-lived signed JWT used as OAuth2 CSRF state."""
        now = datetime.now(UTC)
        payload: dict[str, Any] = {
            "p": provider,
            "n": secrets.token_hex(8),  # nonce for uniqueness
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        }
        if invitation_token_hash is not None:
            payload["invite_hash"] = invitation_token_hash
        return str(jose_jwt.encode(payload, self._settings.jwt_secret_key, algorithm="HS256"))

    def _verify_oauth_state(self, state: str, expected_provider: str) -> dict[str, Any]:
        try:
            payload = cast(
                dict[str, Any],
                jose_jwt.decode(state, self._settings.jwt_secret_key, algorithms=["HS256"]),
            )
            if payload.get("p") != expected_provider:
                raise OAuthProviderError("OAuth state provider mismatch")
            return payload
        except JWTError as exc:
            raise OAuthProviderError("Invalid or expired OAuth state token") from exc

    def _create_email_verification_challenge(
        self, email: str, code: str, expires_at: datetime
    ) -> str:
        nonce = secrets.token_hex(8)
        payload: dict[str, Any] = {
            "type": "email_verification_challenge",
            "email": email.lower().strip(),
            "nonce": nonce,
            "code_hash": self._hash_email_verification_code(code, nonce),
            "exp": int(expires_at.timestamp()),
        }
        return str(jose_jwt.encode(payload, self._settings.jwt_secret_key, algorithm="HS256"))

    def _verify_email_verification_challenge(
        self, email: str, code: str, verification_token: str
    ) -> None:
        try:
            payload = cast(
                dict[str, Any],
                jose_jwt.decode(
                    verification_token,
                    self._settings.jwt_secret_key,
                    algorithms=["HS256"],
                ),
            )
        except JWTError as exc:
            raise EmailNotVerifiedError("Invalid or expired email verification code") from exc

        nonce = payload.get("nonce")
        expected_hash = payload.get("code_hash")
        if (
            payload.get("type") != "email_verification_challenge"
            or payload.get("email") != email.lower().strip()
            or not isinstance(nonce, str)
            or not isinstance(expected_hash, str)
            or not hmac.compare_digest(
                expected_hash, self._hash_email_verification_code(code, nonce)
            )
        ):
            raise EmailNotVerifiedError("Invalid or expired email verification code")

    def _create_email_registration_token(self, email: str) -> str:
        now = datetime.now(UTC)
        payload: dict[str, Any] = {
            "type": "email_registration",
            "email": email.lower().strip(),
            "iat": int(now.timestamp()),
            "exp": int((now + EMAIL_VERIFICATION_REGISTRATION_TTL).timestamp()),
        }
        return str(jose_jwt.encode(payload, self._settings.jwt_secret_key, algorithm="HS256"))

    def _verify_email_registration_token(
        self, email: str, registration_token: str | None
    ) -> None:
        if not registration_token:
            raise EmailNotVerifiedError("Please verify your email before creating an account")
        try:
            payload = cast(
                dict[str, Any],
                jose_jwt.decode(
                    registration_token,
                    self._settings.jwt_secret_key,
                    algorithms=["HS256"],
                ),
            )
        except JWTError as exc:
            raise EmailNotVerifiedError(
                "Please verify your email before creating an account"
            ) from exc
        if (
            payload.get("type") != "email_registration"
            or payload.get("email") != email.lower().strip()
        ):
            raise EmailNotVerifiedError("Please verify your email before creating an account")

    def _hash_email_verification_code(self, code: str, nonce: str) -> str:
        return hashlib.sha256(
            f"{code}:{nonce}:{self._settings.jwt_secret_key}".encode()
        ).hexdigest()

    def _create_password_reset_challenge(
        self, email: str, code: str, expires_at: datetime, *, deliverable: bool
    ) -> str:
        nonce = secrets.token_hex(8)
        payload: dict[str, Any] = {
            # A DISTINCT type from the email-verification challenge, so a token
            # minted for one flow can never be replayed into the other.
            "type": "password_reset_challenge",
            "email": email.lower().strip(),
            "nonce": nonce,
            # An undeliverable challenge is signed over a code the caller was
            # never sent, so it can never be confirmed — the unknown-email path
            # stays indistinguishable from the real one without being usable.
            "code_hash": self._hash_password_reset_code(
                code if deliverable else secrets.token_hex(16), nonce
            ),
            "exp": int(expires_at.timestamp()),
        }
        return str(jose_jwt.encode(payload, self._settings.jwt_secret_key, algorithm="HS256"))

    def _verify_password_reset_challenge(self, email: str, code: str, reset_token: str) -> None:
        try:
            payload = cast(
                dict[str, Any],
                jose_jwt.decode(
                    reset_token,
                    self._settings.jwt_secret_key,
                    algorithms=["HS256"],
                ),
            )
        except JWTError as exc:
            raise InvalidCredentialsError("Invalid or expired reset code") from exc

        nonce = payload.get("nonce")
        expected_hash = payload.get("code_hash")
        if (
            payload.get("type") != "password_reset_challenge"
            or payload.get("email") != email.lower().strip()
            or not isinstance(nonce, str)
            or not isinstance(expected_hash, str)
            or not hmac.compare_digest(expected_hash, self._hash_password_reset_code(code, nonce))
        ):
            raise InvalidCredentialsError("Invalid or expired reset code")

    def _hash_password_reset_code(self, code: str, nonce: str) -> str:
        # Domain-separated from the email-verification digest so an identical
        # (code, nonce) pair does not produce an interchangeable hash.
        return hashlib.sha256(
            f"pwreset:{code}:{nonce}:{self._settings.jwt_secret_key}".encode()
        ).hexdigest()

    # ------------------------------------------------------------------
    # Internal — refresh token
    # ------------------------------------------------------------------

    @staticmethod
    def _hash_refresh_token(raw: str) -> str:
        return hashlib.sha256(raw.encode()).hexdigest()

    async def _issue_token_pair(self, user: User, *, is_new_user: bool = False) -> TokenPair:
        membership = await self._repo.get_membership(user.id, active_only=True, load_account=True)
        if membership is None:
            raise MembershipInactiveError("User has no active account membership")
        _ensure_account_active(membership.account)
        access_token = self._create_access_token(user.id, membership.account_id)
        raw_refresh = secrets.token_urlsafe(64)

        await self._repo.create_refresh_token(
            id=new_id("refresh_token"),
            user_id=user.id,
            token_hash=self._hash_refresh_token(raw_refresh),
            expires_at=datetime.now(UTC) + timedelta(days=self._settings.refresh_token_expire_days),
        )

        return TokenPair(
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=self._settings.access_token_expire_minutes * 60,
            is_new_user=is_new_user,
        )

    # ------------------------------------------------------------------
    # Internal — OAuth provider helpers
    # ------------------------------------------------------------------

    def _validate_provider(self, provider: str) -> None:
        if provider not in OAUTH_PROVIDER_CONFIGS:
            raise OAuthProviderError(
                f"Unknown OAuth provider: {provider!r}. "
                f"Valid values: {list(OAUTH_PROVIDER_CONFIGS)}"
            )

    def _get_provider_creds(self, provider: str) -> tuple[str, str]:
        """Return (client_id, client_secret) for the given provider.

        For Apple, the client_secret is a freshly generated JWT (not a stored secret).
        Raises ``OAuthProviderNotConfiguredError`` if the provider env vars are not set.
        """
        if provider == "google":
            if not self._settings.google_client_id or not self._settings.google_client_secret:
                raise OAuthProviderNotConfiguredError(
                    "Google OAuth2 is not configured. "
                    "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."
                )
            return self._settings.google_client_id, self._settings.google_client_secret

        if provider == "microsoft":
            if not self._settings.microsoft_client_id or not self._settings.microsoft_client_secret:
                raise OAuthProviderNotConfiguredError(
                    "Microsoft OAuth2 is not configured. "
                    "Set MICROSOFT_CLIENT_ID and MICROSOFT_CLIENT_SECRET."
                )
            return self._settings.microsoft_client_id, self._settings.microsoft_client_secret

        if provider == "apple":
            if not self._settings.apple_client_id:
                raise OAuthProviderNotConfiguredError(
                    "Apple Sign In is not configured. "
                    "Set APPLE_CLIENT_ID, APPLE_TEAM_ID, APPLE_KEY_ID, APPLE_PRIVATE_KEY."
                )
            return self._settings.apple_client_id, self._generate_apple_client_secret()

        raise OAuthProviderError(f"Unknown provider: {provider!r}")

    def _generate_apple_client_secret(self) -> str:
        """Generate Apple's JWT-based client secret from the .p8 private key.

        Apple requires a JWT signed with ES256 as the OAuth2 client secret.
        The JWT is valid for up to 6 months; we regenerate it on each request
        to avoid managing expiry.
        """
        required = ["apple_team_id", "apple_key_id", "apple_client_id", "apple_private_key"]
        missing = [f for f in required if not getattr(self._settings, f)]
        if missing:
            raise OAuthProviderNotConfiguredError(f"Apple Sign In missing config: {missing}")
        now = datetime.now(UTC)
        header = {"alg": "ES256", "kid": self._settings.apple_key_id}
        payload: dict[str, Any] = {
            "iss": self._settings.apple_team_id,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(days=180)).timestamp()),
            "aud": "https://appleid.apple.com",
            "sub": self._settings.apple_client_id,
        }
        # Apple private key PEM may have literal \n in env; convert to real newlines.
        # joserfc requires an ECKey object; encode() returns str directly.
        pem = (self._settings.apple_private_key or "").replace("\\n", "\n")
        ec_key = joserfc_jwk.ECKey.import_key(
            pem.encode(), parameters={"kid": self._settings.apple_key_id or ""}
        )
        return joserfc_jwt.encode(header, payload, ec_key)

    async def _fetch_provider_userinfo(
        self, provider: str, client: AsyncOAuth2Client
    ) -> dict[str, Any]:
        if provider == "google":
            resp = await client.get("https://www.googleapis.com/oauth2/v2/userinfo")
            data: dict[str, Any] = resp.json()
            return {
                "provider_user_id": data["id"],
                "email": data.get("email", "").lower(),
                "name": data.get("name"),
                "email_verified": data.get("verified_email", False),
            }

        if provider == "microsoft":
            resp = await client.get("https://graph.microsoft.com/v1.0/me")
            data = resp.json()
            # Microsoft uses 'mail' for personal accounts, 'userPrincipalName' for work
            raw_email = data.get("mail") or data.get("userPrincipalName", "")
            email = raw_email.lower() if "@" in raw_email else ""
            return {
                "provider_user_id": data["id"],
                "email": email,
                "name": data.get("displayName"),
                "email_verified": True,  # Microsoft verifies email before issuing tokens
            }

        if provider == "apple":
            # Apple sends user info in the id_token, not a separate userinfo endpoint
            token_data: dict[str, Any] = dict(client.token or {})
            id_token: str = token_data.get("id_token", "")
            return await self._verify_apple_id_token(id_token)

        raise OAuthProviderError(f"Unknown provider: {provider!r}")

    async def _verify_apple_id_token(self, id_token: str) -> dict[str, Any]:
        """Verify Apple's id_token by fetching Apple's JWKS public keys."""
        try:
            async with httpx.AsyncClient() as http_client:
                resp = await http_client.get("https://appleid.apple.com/auth/keys", timeout=10)
                key_set = joserfc_jwk.KeySet.import_key_set(resp.json())
            token = joserfc_jwt.decode(id_token, key_set)
            # Validate standard time claims (exp, nbf) and Apple-specific issuer.
            # leeway=10 allows 10 s of clock skew.
            registry = joserfc_jwt.JWTClaimsRegistry(
                leeway=10,
                iss={"value": "https://appleid.apple.com"},
            )
            registry.validate(token.claims)
            claims = token.claims
            return {
                "provider_user_id": claims["sub"],
                "email": (claims.get("email") or "").lower(),
                "name": None,  # Name is only in first-login form_post body, not id_token
                "email_verified": bool(claims.get("email_verified", True)),
            }
        except (OAuthProviderNotConfiguredError, OAuthProviderError):
            raise
        except Exception as exc:
            raise OAuthProviderError("Failed to verify Apple identity token") from exc

    async def _login_or_register_oauth_user(
        self,
        provider: str,
        userinfo: dict[str, Any],
        *,
        invitation_token_hash: str | None = None,
    ) -> TokenPair:
        provider_user_id: str = userinfo["provider_user_id"]
        email: str = userinfo.get("email", "")
        is_new = False

        # 1. Check if this OAuth identity is already linked
        oauth_acct = await self._repo.get_oauth_account(provider, provider_user_id)
        if oauth_acct:
            if invitation_token_hash is not None:
                raise AccountMembershipConflictError(
                    "Invitation cannot be accepted by an existing OAuth identity"
                )
            user = await self._repo.get_user_by_id(oauth_acct.user_id)
            if not user or not user.is_active:
                raise UserInactiveError("Account inactive")
            return await self._issue_token_pair(user)

        # 2. Check if a user with the same email already exists → link the provider
        user = await self._repo.get_user_by_email(email) if email else None

        if invitation_token_hash is not None:
            if user is not None:
                raise AccountMembershipConflictError(
                    "This email already belongs to an account in single-account V1"
                )
            return await self._accept_oauth_invitation(
                provider,
                userinfo,
                invitation_token_hash=invitation_token_hash,
            )

        if user:
            await self._repo.create_oauth_account(
                id=new_id("oauth_account"),
                user_id=user.id,
                provider=OAuthProvider(provider),
                provider_user_id=provider_user_id,
                provider_email=email or None,
            )
        else:
            # 3. Brand-new user — create account, user, and OAuth link atomically
            is_new = True
            account_id = new_id("account")
            user_id = new_id("user")

            name: str = userinfo.get("name") or ""
            parts = name.split(" ", 1)
            first_name = parts[0] or None
            last_name = (parts[1] if len(parts) > 1 else None) or None

            account_kwargs: dict[str, Any] = {
                "id": account_id,
                "account_type": AccountType.individual,
                "email": email,
                "country": "IN",  # default; user updates in onboarding
                "is_email_verified": userinfo.get("email_verified", True),
            }
            user_kwargs: dict[str, Any] = {
                "id": user_id,
                "email": email,
                "password_hash": None,
                "is_active": True,
            }
            oauth_kwargs: dict[str, Any] = {
                "id": new_id("oauth_account"),
                "user_id": user_id,
                "provider": OAuthProvider(provider),
                "provider_user_id": provider_user_id,
                "provider_email": email or None,
            }
            _, user = await self._repo.create_account_with_user(
                account_kwargs,
                user_kwargs,
                oauth_kwargs,
                profile_kwargs={
                    "id": new_id("user_profile"),
                    "user_id": user_id,
                    "first_name": first_name,
                    "last_name": last_name,
                    "timezone": "UTC",
                },
            )

        return await self._issue_token_pair(user, is_new_user=is_new)

    async def _accept_oauth_invitation(
        self,
        provider: str,
        userinfo: dict[str, Any],
        *,
        invitation_token_hash: str,
    ) -> TokenPair:
        row = await self._repo.get_invitation_by_hash(invitation_token_hash)
        self._validate_invitation(row)
        assert row is not None

        email = userinfo.get("email", "")
        if not email or pii_crypto.normalize_email(email) != row.email:
            raise InvitationEmailMismatchError(
                "OAuth email does not match the invitation email"
            )

        provider_user_id: str = userinfo["provider_user_id"]
        name: str = userinfo.get("name") or ""
        parts = name.split(" ", 1)
        first_name = parts[0] or None
        last_name = (parts[1] if len(parts) > 1 else None) or None
        user_id = new_id("user")

        user = await self._repo.accept_invitation_with_user(
            row.id,
            {
                "id": user_id,
                "email": row.email,
                "password_hash": None,
                "is_active": True,
            },
            {
                "id": new_id("user_profile"),
                "user_id": user_id,
                "first_name": first_name,
                "last_name": last_name,
                "timezone": "UTC",
            },
            oauth_kwargs={
                "id": new_id("oauth_account"),
                "user_id": user_id,
                "provider": OAuthProvider(provider),
                "provider_user_id": provider_user_id,
                "provider_email": email or None,
            },
        )
        if user is None:
            raise InvitationUnavailableError("Invitation is no longer available")
        membership = await self._repo.get_membership(user.id, active_only=True)
        assert membership is not None
        await self._repo.record_audit_event(
            account_id=membership.account_id,
            actor_user_id=user.id,
            action="invitation.accepted",
            target_type="membership",
            target_id=membership.id,
            details={"provider": provider},
        )
        return await self._issue_token_pair(user, is_new_user=True)
