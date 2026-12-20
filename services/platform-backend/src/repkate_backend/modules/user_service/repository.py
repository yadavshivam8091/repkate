"""Auth repository — data access for the auth module's own tables."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import selectinload

from repkate_backend.common import pii_crypto
from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseRepository
from repkate_backend.shared.activity import ActivityEvent

from .access_models import (
    MembershipRole,
    Permission,
    Role,
    RolePermission,
)
from .models import (
    Account,
    AccountInvitation,
    AccountNotificationPrefs,
    InvitationStatus,
    Membership,
    MembershipStatus,
    OAuthAccount,
    OtpCode,
    OwnershipRecovery,
    OwnershipRecoveryStatus,
    PlatformMembership,
    PlatformRole,
    RefreshToken,
    User,
    UserProfile,
)


class AuthRepository(BaseRepository):
    """Persistence for accounts, users, OAuth accounts, refresh tokens, OTP codes."""

    # ------------------------------------------------------------------
    # Account
    # ------------------------------------------------------------------

    async def get_account_by_id(self, account_id: str) -> Account | None:
        async with self._session_factory() as session:
            result = await session.execute(select(Account).where(Account.id == account_id))
            return result.scalar_one_or_none()

    async def get_account_by_email(self, email: str) -> Account | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Account).where(
                    Account.email_hash == pii_crypto.hash_lookup(email, normalizer="email")
                )
            )
            return result.scalar_one_or_none()

    async def update_account(self, account_id: str, **values: Any) -> Account | None:
        """Set plain account columns. Encrypted fields (company_name, gst_number)
        go through the model's property setters, which is why this assigns
        attributes rather than issuing an UPDATE ... SET."""
        async with self._session_factory() as session:
            result = await session.execute(select(Account).where(Account.id == account_id))
            account = result.scalar_one_or_none()
            if account is None:
                return None
            for key, value in values.items():
                setattr(account, key, value)
            await session.commit()
            await session.refresh(account)
            return account

    async def suspend_non_owner_memberships(self, account_id: str, *, actor_user_id: str) -> int:
        """Suspend every membership on the account except owners and the actor.

        Suspend, not delete: the membership row is the audit trail of who had
        access, and the status column is what gates authentication. Returns the
        number of rows actually changed.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(Membership)
                .where(Membership.account_id == account_id)
                .options(selectinload(Membership.role_assignments))
            )
            changed = 0
            for membership in result.scalars().all():
                if membership.user_id == actor_user_id:
                    continue
                if membership.status == MembershipStatus.suspended:
                    continue
                assignments = list(membership.role_assignments or [])
                role = getattr(assignments[0], "role", None) if assignments else None
                if getattr(role, "key", None) == "owner":
                    continue
                membership.status = MembershipStatus.suspended
                changed += 1
            if changed:
                await session.commit()
            return changed

    async def get_notification_prefs(self, account_id: str) -> AccountNotificationPrefs | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AccountNotificationPrefs).where(
                    AccountNotificationPrefs.account_id == account_id
                )
            )
            return result.scalar_one_or_none()

    async def upsert_notification_prefs(
        self, account_id: str, **values: bool
    ) -> AccountNotificationPrefs:
        # created_by / updated_by are stamped automatically by the audit listener.
        async with self._session_factory() as session:
            result = await session.execute(
                select(AccountNotificationPrefs).where(
                    AccountNotificationPrefs.account_id == account_id
                )
            )
            row = result.scalar_one_or_none()
            if row is None:
                row = AccountNotificationPrefs(account_id=account_id, **values)
                session.add(row)
            else:
                for k, v in values.items():
                    setattr(row, k, v)
            await session.commit()
            await session.refresh(row)
            return row

    # ------------------------------------------------------------------
    # User
    # ------------------------------------------------------------------

    async def get_user_by_id(
        self,
        user_id: str,
        *,
        load_account: bool = False,
        load_profile: bool = False,
    ) -> User | None:
        async with self._session_factory() as session:
            query = select(User).where(User.id == user_id)
            if load_account:
                query = query.options(
                    selectinload(User.memberships).selectinload(Membership.account),
                    selectinload(User.memberships)
                    .selectinload(Membership.role_assignments)
                    .selectinload(MembershipRole.role),
                )
            if load_profile:
                query = query.options(selectinload(User.profile))
            result = await session.execute(query)
            return result.scalar_one_or_none()

    async def get_user_by_email(self, email: str) -> User | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(User).where(
                    User.email_hash == pii_crypto.hash_lookup(email, normalizer="email")
                )
            )
            return result.scalar_one_or_none()

    # ------------------------------------------------------------------
    # Atomic account + user creation (registration / OAuth first-login)
    # ------------------------------------------------------------------

    async def create_account_with_user(
        self,
        account_kwargs: dict[str, Any],
        user_kwargs: dict[str, Any],
        oauth_kwargs: dict[str, Any] | None = None,
        profile_kwargs: dict[str, Any] | None = None,
    ) -> tuple[Account, User]:
        """Create an Account, its User, and optionally an OAuthAccount atomically."""
        async with self._session_factory() as session:
            owner_role_id = await self._get_system_role_id(session, "owner")
            account = Account(**account_kwargs)
            normalized_user_kwargs = dict(user_kwargs)
            normalized_user_kwargs.pop("account_id", None)
            user = User(**normalized_user_kwargs)
            session.add(account)
            await session.flush()
            session.add(user)
            await session.flush()
            if profile_kwargs is not None:
                session.add(UserProfile(**profile_kwargs))
            membership = Membership(
                id=new_id("membership"),
                account_id=account.id,
                user_id=user.id,
                status=MembershipStatus.active,
                joined_at=datetime.now(UTC),
            )
            session.add(membership)
            session.add(
                MembershipRole(
                    id=new_id("membership_role"),
                    membership_id=membership.id,
                    role_id=owner_role_id,
                )
            )
            if oauth_kwargs is not None:
                session.add(OAuthAccount(**oauth_kwargs))
            await session.commit()
            return account, user

    async def get_membership(
        self,
        user_id: str,
        *,
        account_id: str | None = None,
        active_only: bool = False,
        load_account: bool = False,
    ) -> Membership | None:
        async with self._session_factory() as session:
            query = select(Membership).where(Membership.user_id == user_id)
            if account_id is not None:
                query = query.where(Membership.account_id == account_id)
            if active_only:
                query = query.where(Membership.status == MembershipStatus.active)
            if load_account:
                query = query.options(selectinload(Membership.account))
            query = query.options(
                selectinload(Membership.role_assignments).selectinload(MembershipRole.role)
            )
            result = await session.execute(query)
            return result.scalar_one_or_none()

    async def list_memberships(self, account_id: str) -> list[Membership]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Membership)
                .options(
                    selectinload(Membership.user).selectinload(User.profile),
                    selectinload(Membership.role_assignments).selectinload(MembershipRole.role),
                )
                .where(Membership.account_id == account_id)
                .order_by(Membership.created_at.asc())
            )
            return list(result.scalars().all())

    async def list_pending_invitations(
        self, account_id: str
    ) -> list[tuple[AccountInvitation, Role]]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AccountInvitation, Role)
                .join(Role, Role.id == AccountInvitation.role_id)
                .where(
                    AccountInvitation.account_id == account_id,
                    AccountInvitation.status == InvitationStatus.pending,
                    AccountInvitation.expires_at > datetime.now(UTC),
                )
                .order_by(AccountInvitation.created_at.asc())
            )
            return [(invitation, role) for invitation, role in result.tuples()]

    async def update_profile(self, user_id: str, **values: Any) -> UserProfile | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserProfile).where(UserProfile.user_id == user_id)
            )
            profile = result.scalar_one_or_none()
            if profile is None:
                return None
            for key, value in values.items():
                setattr(profile, key, value)
            await session.commit()
            await session.refresh(profile)
            return profile

    async def get_membership_by_id(
        self, membership_id: str, account_id: str
    ) -> Membership | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Membership)
                .options(selectinload(Membership.role_assignments).selectinload(MembershipRole.role))
                .where(Membership.id == membership_id, Membership.account_id == account_id)
            )
            return result.scalar_one_or_none()

    async def update_membership(
        self, membership_id: str, account_id: str, **values: Any
    ) -> Membership | None:
        async with self._session_factory() as session:
            await session.execute(
                update(Membership)
                .where(Membership.id == membership_id, Membership.account_id == account_id)
                .values(**values)
            )
            await session.commit()
            result = await session.execute(
                select(Membership)
                .options(selectinload(Membership.role_assignments).selectinload(MembershipRole.role))
                .where(Membership.id == membership_id, Membership.account_id == account_id)
            )
            return result.scalar_one_or_none()

    async def update_membership_role(
        self, membership_id: str, role_id: str, assigned_by_user_id: str | None
    ) -> None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(MembershipRole).where(MembershipRole.membership_id == membership_id)
            )
            assignment = result.scalar_one_or_none()
            if assignment is None:
                session.add(
                    MembershipRole(
                        id=new_id("membership_role"),
                        membership_id=membership_id,
                        role_id=role_id,
                        assigned_by_user_id=assigned_by_user_id,
                    )
                )
            else:
                assignment.role_id = role_id
                assignment.assigned_by_user_id = assigned_by_user_id
            await session.commit()

    async def get_system_role_id(self, key: str) -> str:
        async with self._session_factory() as session:
            return await self._get_system_role_id(session, key)

    async def get_role_key(self, role_id: str, *, account_id: str | None = None) -> str | None:
        async with self._session_factory() as session:
            query = select(Role.key).where(Role.id == role_id)
            if account_id is not None:
                query = query.where(or_(Role.account_id.is_(None), Role.account_id == account_id))
            result = await session.execute(query)
            return result.scalar_one_or_none()

    async def list_available_roles(self, account_id: str | None = None) -> list[Role]:
        async with self._session_factory() as session:
            query = select(Role)
            if account_id is None:
                query = query.where(Role.account_id.is_(None))
            else:
                query = query.where(or_(Role.account_id.is_(None), Role.account_id == account_id))
            result = await session.execute(query)
            rows = list(result.scalars().all())
            rows.sort(key=lambda row: (row.sort_order, row.name.lower()))
            return rows

    async def list_roles_with_permissions(self, account_id: str | None = None) -> list[Role]:
        async with self._session_factory() as session:
            query = select(Role).options(
                selectinload(Role.permission_links).selectinload(RolePermission.permission)
            )
            if account_id is None:
                query = query.where(Role.account_id.is_(None))
            else:
                query = query.where(or_(Role.account_id.is_(None), Role.account_id == account_id))
            result = await session.execute(query)
            rows = list(result.scalars().all())
            rows.sort(key=lambda row: (row.sort_order, row.name.lower()))
            return rows

    async def list_permissions(self) -> list[Permission]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Permission).order_by(Permission.category, Permission.sort_order)
            )
            return list(result.scalars().all())

    async def get_permissions_by_keys(self, keys: list[str]) -> list[Permission]:
        async with self._session_factory() as session:
            result = await session.execute(select(Permission).where(Permission.key.in_(keys)))
            return list(result.scalars().all())

    async def role_key_exists(self, account_id: str, key: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Role.id).where(Role.account_id == account_id, Role.key == key)
            )
            return result.scalar_one_or_none() is not None

    async def create_custom_role(
        self,
        *,
        account_id: str,
        key: str,
        name: str,
        description: str,
        permission_ids: list[str],
        created_by_user_id: str,
    ) -> Role:
        async with self._session_factory() as session:
            role = Role(
                id=new_id("role"),
                account_id=account_id,
                key=key,
                name=name,
                description=description,
                is_system=False,
                is_editable=True,
                created_by_user_id=created_by_user_id,
            )
            session.add(role)
            session.add_all(
                RolePermission(
                    id=new_id("role_permission"),
                    role_id=role.id,
                    permission_id=permission_id,
                )
                for permission_id in permission_ids
            )
            await session.commit()
            result = await session.execute(
                select(Role)
                .options(
                    selectinload(Role.permission_links).selectinload(
                        RolePermission.permission
                    )
                )
                .where(Role.id == role.id)
            )
            return result.scalar_one()

    async def list_membership_permission_keys(self, membership_id: str) -> frozenset[str]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Permission.key)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .join(MembershipRole, MembershipRole.role_id == RolePermission.role_id)
                .where(MembershipRole.membership_id == membership_id)
                .distinct()
            )
            return frozenset(str(key) for key in result.scalars().all())

    async def revoke_pending_invitations(self, account_id: str, email: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(AccountInvitation)
                .where(
                    AccountInvitation.account_id == account_id,
                    AccountInvitation.email_hash
                    == pii_crypto.hash_lookup(email, normalizer="email"),
                    AccountInvitation.status == InvitationStatus.pending,
                )
                .values(status=InvitationStatus.revoked, revoked_at=datetime.now(UTC))
            )
            await session.commit()

    async def create_invitation(self, **kwargs: Any) -> AccountInvitation:
        async with self._session_factory() as session:
            invitation = AccountInvitation(**kwargs)
            session.add(invitation)
            await session.commit()
            await session.refresh(invitation)
            return invitation

    async def get_latest_invitation_for_email(
        self, account_id: str, email: str
    ) -> AccountInvitation | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AccountInvitation)
                .where(
                    AccountInvitation.account_id == account_id,
                    AccountInvitation.email_hash
                    == pii_crypto.hash_lookup(email, normalizer="email"),
                )
                .order_by(AccountInvitation.created_at.desc())
                .limit(1)
            )
            return result.scalar_one_or_none()

    async def get_invitation_by_hash(
        self, token_hash: str, *, load_account: bool = False
    ) -> AccountInvitation | None:
        async with self._session_factory() as session:
            query = select(AccountInvitation).where(AccountInvitation.token_hash == token_hash)
            if load_account:
                query = query.options(selectinload(AccountInvitation.account))
            result = await session.execute(query)
            return result.scalar_one_or_none()

    async def scrub_expired_invitations(self, cutoff: datetime) -> int:
        """Remove sensitive invite fields once audit-retention delay has elapsed."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(AccountInvitation).where(AccountInvitation.expires_at < cutoff)
            )
            rows = list(result.scalars().all())
            now = datetime.now(UTC)
            for row in rows:
                row.email = f"scrubbed+{row.id}@deleted.invalid"
                row.token_hash = self._scrubbed_token_hash(row.id)
                if row.status == InvitationStatus.pending:
                    row.status = InvitationStatus.revoked
                if row.revoked_at is None and row.accepted_at is None:
                    row.revoked_at = now
            await session.commit()
            return len(rows)

    @staticmethod
    def _scrubbed_token_hash(invitation_id: str) -> str:
        import hashlib

        return hashlib.sha256(f"scrubbed:{invitation_id}".encode()).hexdigest()

    @staticmethod
    async def _get_system_role_id(session: Any, key: str) -> str:
        result = await session.execute(
            select(Role.id).where(Role.account_id.is_(None), Role.key == key)
        )
        role_id = result.scalar_one_or_none()
        if role_id is None:
            raise RuntimeError(f"System role {key!r} is not seeded")
        return str(role_id)

    async def accept_invitation_with_user(
        self,
        invitation_id: str,
        user_kwargs: dict[str, Any],
        profile_kwargs: dict[str, Any],
        oauth_kwargs: dict[str, Any] | None = None,
    ) -> User | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AccountInvitation)
                .where(
                    AccountInvitation.id == invitation_id,
                    AccountInvitation.status == InvitationStatus.pending,
                )
                .with_for_update()
            )
            invitation = result.scalar_one_or_none()
            if invitation is None:
                return None
            user = User(**user_kwargs)
            session.add(user)
            await session.flush()
            session.add(UserProfile(**profile_kwargs))
            if oauth_kwargs is not None:
                session.add(OAuthAccount(**oauth_kwargs))
            membership = Membership(
                id=new_id("membership"),
                account_id=invitation.account_id,
                user_id=user.id,
                status=MembershipStatus.active,
                invited_by_user_id=invitation.invited_by_user_id,
                joined_at=datetime.now(UTC),
            )
            session.add(membership)
            session.add(
                MembershipRole(
                    id=new_id("membership_role"),
                    membership_id=membership.id,
                    role_id=invitation.role_id,
                    assigned_by_user_id=invitation.invited_by_user_id,
                )
            )
            invitation.status = InvitationStatus.accepted
            invitation.accepted_at = datetime.now(UTC)
            await session.commit()
            return user

    async def is_platform_super_admin(self, user_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                select(PlatformMembership.id).where(
                    PlatformMembership.user_id == user_id,
                    PlatformMembership.role == PlatformRole.super_admin,
                    PlatformMembership.is_active.is_(True),
                )
            )
            return result.scalar_one_or_none() is not None

    async def get_active_platform_role(self, user_id: str) -> PlatformRole | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(PlatformMembership.role).where(
                    PlatformMembership.user_id == user_id,
                    PlatformMembership.is_active.is_(True),
                )
            )
            return result.scalar_one_or_none()

    async def list_platform_memberships(self) -> list[tuple[PlatformMembership, str]]:
        """Every active internal operator, with their email — for the roster."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(PlatformMembership, User)
                .join(User, User.id == PlatformMembership.user_id)
                .where(PlatformMembership.is_active.is_(True))
            )
            return [(row.PlatformMembership, row.User.email) for row in result]

    async def grant_platform_role(self, user_id: str, role: PlatformRole) -> PlatformMembership:
        """Upsert — one active row per user (``uq_platform_membership_user``)."""
        async with self._session_factory() as session:
            existing = await session.execute(
                select(PlatformMembership).where(PlatformMembership.user_id == user_id)
            )
            row = existing.scalar_one_or_none()
            if row is None:
                row = PlatformMembership(
                    id=new_id("platform_membership"), user_id=user_id, role=role
                )
                session.add(row)
            else:
                row.role = role
                row.is_active = True
            await session.commit()
            await session.refresh(row)
            return row

    async def revoke_platform_role(self, user_id: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(PlatformMembership)
                .where(PlatformMembership.user_id == user_id)
                .values(is_active=False)
            )
            await session.commit()

    async def record_audit_event(
        self,
        *,
        account_id: str,
        actor_user_id: str | None,
        action: str,
        target_type: str,
        target_id: str,
        details: dict[str, object] | None = None,
    ) -> None:
        """Membership and account changes, into the product-wide activity log.

        The signature is unchanged so its callers are: only the destination
        moved. `account_audit_event` held the same five columns, had this one
        writer and never accumulated a row — a second log with a narrower reach
        was a place for account history to go and not be found.
        """
        async with self._session_factory() as session:
            session.add(
                ActivityEvent(
                    id=new_id("activity_event"),
                    account_id=account_id,
                    actor_kind="user" if actor_user_id else "system",
                    actor_user_id=actor_user_id,
                    action=action,
                    subject_type=target_type,
                    subject_id=target_id,
                    # The sentence is composed here rather than at render time:
                    # a feed showing five kinds of row cannot be the place that
                    # knows what "role_changed" means for each of them.
                    summary=f"{action.replace('_', ' ').capitalize()} — {target_type}",
                    details=dict(details or {}),
                )
            )
            await session.commit()

    async def create_ownership_recovery(self, **kwargs: Any) -> OwnershipRecovery:
        async with self._session_factory() as session:
            row = OwnershipRecovery(**kwargs)
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row

    async def get_ownership_recovery_by_hash(
        self, token_hash: str
    ) -> OwnershipRecovery | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(OwnershipRecovery).where(OwnershipRecovery.token_hash == token_hash)
            )
            return result.scalar_one_or_none()

    async def complete_ownership_recovery(
        self, recovery_id: str, accepting_user_id: str
    ) -> tuple[OwnershipRecovery, str] | None:
        async with self._session_factory() as session:
            owner_role_id = await self._get_system_role_id(session, "owner")
            admin_role_id = await self._get_system_role_id(session, "admin")
            result = await session.execute(
                select(OwnershipRecovery)
                .where(
                    OwnershipRecovery.id == recovery_id,
                    OwnershipRecovery.status == OwnershipRecoveryStatus.pending,
                )
                .with_for_update()
            )
            recovery = result.scalar_one_or_none()
            if recovery is None:
                return None
            target_result = await session.execute(
                select(Membership).where(
                    Membership.id == recovery.target_membership_id,
                    Membership.account_id == recovery.account_id,
                    Membership.user_id == accepting_user_id,
                    Membership.status == MembershipStatus.active,
                )
            )
            target = target_result.scalar_one_or_none()
            if target is None:
                return None
            owner_result = await session.execute(
                select(Membership)
                .join(MembershipRole, MembershipRole.membership_id == Membership.id)
                .where(
                    Membership.account_id == recovery.account_id,
                    MembershipRole.role_id == owner_role_id,
                )
            )
            owner = owner_result.scalar_one()
            owner_assignment_result = await session.execute(
                select(MembershipRole).where(MembershipRole.membership_id == owner.id)
            )
            target_assignment_result = await session.execute(
                select(MembershipRole).where(MembershipRole.membership_id == target.id)
            )
            owner_assignment_result.scalar_one().role_id = admin_role_id
            target_assignment_result.scalar_one().role_id = owner_role_id
            recovery.status = OwnershipRecoveryStatus.accepted
            recovery.accepted_at = datetime.now(UTC)
            await session.commit()
            return recovery, owner.user_id

    # ------------------------------------------------------------------
    # OAuth accounts
    # ------------------------------------------------------------------

    async def get_oauth_account(self, provider: str, provider_user_id: str) -> OAuthAccount | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(OAuthAccount).where(
                    OAuthAccount.provider == provider,
                    OAuthAccount.provider_user_id == provider_user_id,
                )
            )
            return result.scalar_one_or_none()

    async def create_oauth_account(self, **kwargs: Any) -> OAuthAccount:
        async with self._session_factory() as session:
            oauth_account = OAuthAccount(**kwargs)
            session.add(oauth_account)
            await session.commit()
            return oauth_account

    # ------------------------------------------------------------------
    # Refresh tokens
    # ------------------------------------------------------------------

    async def create_refresh_token(self, **kwargs: Any) -> RefreshToken:
        async with self._session_factory() as session:
            token = RefreshToken(**kwargs)
            session.add(token)
            await session.commit()
            return token

    async def get_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(RefreshToken).where(RefreshToken.token_hash == token_hash)
            )
            return result.scalar_one_or_none()

    async def revoke_refresh_token(self, token_id: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.id == token_id)
                .values(revoked_at=datetime.now(UTC))
            )
            await session.commit()

    async def set_user_password_hash(self, user_id: str, password_hash: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(User).where(User.id == user_id).values(password_hash=password_hash)
            )
            await session.commit()

    async def revoke_all_user_refresh_tokens(self, user_id: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id == user_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=datetime.now(UTC))
            )
            await session.commit()

    # ------------------------------------------------------------------
    # OTP codes (mobile login — SMS provider TBD)
    # ------------------------------------------------------------------

    async def create_otp_code(self, **kwargs: Any) -> OtpCode:
        async with self._session_factory() as session:
            otp = OtpCode(**kwargs)
            session.add(otp)
            await session.commit()
            return otp

    async def get_latest_active_otp(self, phone: str) -> OtpCode | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(OtpCode)
                .where(
                    OtpCode.phone_hash == pii_crypto.hash_lookup(phone, normalizer="phone"),
                    OtpCode.used_at.is_(None),
                )
                .order_by(OtpCode.created_at.desc())
                .limit(1)
            )
            return result.scalar_one_or_none()

    async def mark_otp_used(self, otp_id: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(OtpCode).where(OtpCode.id == otp_id).values(used_at=datetime.now(UTC))
            )
            await session.commit()
