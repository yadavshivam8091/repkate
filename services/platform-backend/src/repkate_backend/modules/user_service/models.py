"""Auth ORM models — accounts, users, OAuth accounts, refresh tokens, OTP codes."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from repkate_backend.common import pii_crypto
from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin

if TYPE_CHECKING:
    from .access_models import MembershipRole

# Enums


class AccountType(enum.StrEnum):
    individual = "individual"
    organization = "organization"


class AccountStatus(enum.StrEnum):
    active = "active"
    suspended = "suspended"
    deactivated = "deactivated"
    deletion_requested = "deletion_requested"
    deleted = "deleted"


class CompanySize(enum.StrEnum):
    micro = "1_10"
    small = "11_50"
    medium = "51_200"
    large = "200_plus"


class MemberRole(enum.StrEnum):
    """Customer account roles."""

    owner = "owner"
    admin = "admin"
    member = "member"


class MembershipStatus(enum.StrEnum):
    invited = "invited"
    active = "active"
    suspended = "suspended"


class InvitationStatus(enum.StrEnum):
    pending = "pending"
    accepted = "accepted"
    revoked = "revoked"


class OwnershipRecoveryStatus(enum.StrEnum):
    pending = "pending"
    accepted = "accepted"
    expired = "expired"


class PlatformRole(enum.StrEnum):
    """Internal Repkate support roles, separate from customer membership."""

    super_admin = "super_admin"
    ops_admin = "ops_admin"
    ops_member = "ops_member"
    ops_viewer = "ops_viewer"


class OAuthProvider(enum.StrEnum):
    google = "google"
    microsoft = "microsoft"
    apple = "apple"


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class Account(Base, IdMixin, TimestampMixin):
    """Customer account — the billing and isolation unit.

    One account per business/individual. A ``User`` (login identity) is linked
    to exactly one account for V1; membership will model multi-user teams later.
    """

    __tablename__ = "account"
    __table_args__ = (
        UniqueConstraint("email_hash", name="uq_account_email_hash"),
        UniqueConstraint("phone_hash", name="uq_account_phone_hash"),
    )

    account_type: Mapped[AccountType] = mapped_column(
        SAEnum(AccountType, name="account_type_enum", native_enum=False, validate_strings=True),
        nullable=False,
    )
    status: Mapped[AccountStatus] = mapped_column(
        SAEnum(
            AccountStatus,
            name="account_status_enum",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
        default=AccountStatus.active,
        server_default="active",
        index=True,
    )
    _email: Mapped[str] = mapped_column("email", Text, nullable=False)
    email_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    _phone: Mapped[str | None] = mapped_column("phone", Text, nullable=True)
    phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # ISO 3166-1 alpha-2 country code, e.g. "IN", "US"
    country: Mapped[str] = mapped_column(
        String(2), nullable=False, default="IN", server_default="IN"
    )
    is_email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_phone_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Null until the user explicitly accepts; required before using paid features.
    terms_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deletion_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_requested_by_user_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("user.id", ondelete="SET NULL"), nullable=True
    )

    # Organization-only fields
    _company_name: Mapped[str | None] = mapped_column("company_name", Text, nullable=True)
    company_size: Mapped[CompanySize | None] = mapped_column(
        SAEnum(CompanySize, name="company_size_enum", native_enum=False, validate_strings=True),
        nullable=True,
    )
    # GST number is 15 chars; optional even for businesses (collected in onboarding)
    _gst_number: Mapped[str | None] = mapped_column("gst_number", Text, nullable=True)
    gst_number_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    memberships: Mapped[list[Membership]] = relationship(
        "Membership", back_populates="account", lazy="raise"
    )

    @property
    def email(self) -> str:
        value = pii_crypto.decrypt(self._email)
        assert value is not None
        return value

    @email.setter
    def email(self, value: str) -> None:
        normalized = pii_crypto.normalize_email(value)
        self._email = pii_crypto.encrypt(normalized) or ""
        self.email_hash = pii_crypto.hash_lookup(normalized, normalizer="email") or ""

    @property
    def phone(self) -> str | None:
        return pii_crypto.decrypt(self._phone)

    @phone.setter
    def phone(self, value: str | None) -> None:
        normalized = pii_crypto.normalize_phone(value) if value is not None else None
        self._phone = pii_crypto.encrypt(normalized)
        self.phone_hash = pii_crypto.hash_lookup(normalized, normalizer="phone")

    @property
    def company_name(self) -> str | None:
        return pii_crypto.decrypt(self._company_name)

    @company_name.setter
    def company_name(self, value: str | None) -> None:
        self._company_name = pii_crypto.encrypt(value)

    @property
    def gst_number(self) -> str | None:
        return pii_crypto.decrypt(self._gst_number)

    @gst_number.setter
    def gst_number(self, value: str | None) -> None:
        normalized = pii_crypto.normalize_gst(value) if value is not None else None
        self._gst_number = pii_crypto.encrypt(normalized)
        self.gst_number_hash = pii_crypto.hash_lookup(normalized, normalizer="gst")


class User(Base, IdMixin, TimestampMixin):
    """Login identity — the entity that authenticates and holds credentials.

    ``password_hash`` is NULL for users who only use social login.
    One user per account for V1; Membership expands this to N users later.
    """

    __tablename__ = "user"
    __table_args__ = (UniqueConstraint("email_hash", name="uq_user_email_hash"),)

    _email: Mapped[str] = mapped_column("email", Text, nullable=False)
    email_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # NULL for OAuth-only accounts; populated when user sets/resets password.
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    profile: Mapped[UserProfile | None] = relationship(
        "UserProfile", back_populates="user", lazy="raise", cascade="all, delete-orphan"
    )
    memberships: Mapped[list[Membership]] = relationship(
        "Membership",
        back_populates="user",
        foreign_keys="Membership.user_id",
        lazy="raise",
        cascade="all, delete-orphan",
    )
    oauth_accounts: Mapped[list[OAuthAccount]] = relationship(
        "OAuthAccount", back_populates="user", lazy="raise", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        "RefreshToken", back_populates="user", lazy="raise", cascade="all, delete-orphan"
    )

    @property
    def email(self) -> str:
        value = pii_crypto.decrypt(self._email)
        assert value is not None
        return value

    @email.setter
    def email(self, value: str) -> None:
        normalized = pii_crypto.normalize_email(value)
        self._email = pii_crypto.encrypt(normalized) or ""
        self.email_hash = pii_crypto.hash_lookup(normalized, normalizer="email") or ""


class Membership(Base, IdMixin, TimestampMixin):
    """User's role within an account — enables multi-user team access (future).

    V1: exactly one Membership row per account (the owner). The owner is created
    automatically on registration and cannot be removed.
    """

    __tablename__ = "membership"
    __table_args__ = (
        UniqueConstraint("account_id", "user_id", name="uq_membership_account_user"),
        UniqueConstraint("user_id", name="uq_membership_user_v1"),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[MembershipStatus] = mapped_column(
        SAEnum(
            MembershipStatus,
            name="membership_status_enum",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
        default=MembershipStatus.active,
        server_default="active",
    )
    invited_by_user_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("user.id", ondelete="SET NULL"), nullable=True
    )
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    account: Mapped[Account] = relationship(
        "Account", back_populates="memberships", lazy="raise"
    )
    user: Mapped[User] = relationship(
        "User", back_populates="memberships", foreign_keys=[user_id], lazy="raise"
    )
    role_assignments: Mapped[list[MembershipRole]] = relationship(
        "MembershipRole", lazy="raise", cascade="all, delete-orphan"
    )


class UserProfile(Base, IdMixin, TimestampMixin):
    """Personal profile fields owned by a login identity."""

    __tablename__ = "user_profile"
    __table_args__ = (UniqueConstraint("user_id", name="uq_user_profile_user"),)

    user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    _first_name: Mapped[str | None] = mapped_column("first_name", Text, nullable=True)
    _last_name: Mapped[str | None] = mapped_column("last_name", Text, nullable=True)
    _phone: Mapped[str | None] = mapped_column("phone", Text, nullable=True)
    avatar_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    timezone: Mapped[str] = mapped_column(
        String(100), nullable=False, default="UTC", server_default="UTC"
    )

    user: Mapped[User] = relationship("User", back_populates="profile", lazy="raise")

    @property
    def first_name(self) -> str | None:
        return pii_crypto.decrypt(self._first_name)

    @first_name.setter
    def first_name(self, value: str | None) -> None:
        self._first_name = pii_crypto.encrypt(value)

    @property
    def last_name(self) -> str | None:
        return pii_crypto.decrypt(self._last_name)

    @last_name.setter
    def last_name(self, value: str | None) -> None:
        self._last_name = pii_crypto.encrypt(value)

    @property
    def phone(self) -> str | None:
        return pii_crypto.decrypt(self._phone)

    @phone.setter
    def phone(self, value: str | None) -> None:
        normalized = pii_crypto.normalize_phone(value) if value is not None else None
        self._phone = pii_crypto.encrypt(normalized)


class AccountInvitation(Base, IdMixin, TimestampMixin):
    """Single-use invitation capability. Only the token hash is persisted."""

    __tablename__ = "account_invitation"
    __table_args__ = (
        Index("ix_account_invitation_account_email_hash", "account_id", "email_hash"),
        Index("ix_account_invitation_role_id", "role_id"),
        UniqueConstraint("token_hash", name="uq_account_invitation_token_hash"),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=False
    )
    _email: Mapped[str] = mapped_column("email", Text, nullable=False)
    email_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    role_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("role.id", ondelete="RESTRICT"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[InvitationStatus] = mapped_column(
        SAEnum(InvitationStatus, name="invitation_status_enum", native_enum=False),
        nullable=False,
        default=InvitationStatus.pending,
        server_default="pending",
    )
    invited_by_user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("user.id", ondelete="RESTRICT"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    account: Mapped[Account] = relationship("Account", lazy="raise")

    @property
    def email(self) -> str:
        value = pii_crypto.decrypt(self._email)
        assert value is not None
        return value

    @email.setter
    def email(self, value: str) -> None:
        normalized = pii_crypto.normalize_email(value)
        self._email = pii_crypto.encrypt(normalized) or ""
        self.email_hash = pii_crypto.hash_lookup(normalized, normalizer="email") or ""


class OwnershipRecovery(Base, IdMixin, TimestampMixin):
    """Time-boxed super-admin initiated account ownership transfer."""

    __tablename__ = "ownership_recovery"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_ownership_recovery_token"),)

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=False
    )
    target_membership_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("membership.id", ondelete="CASCADE"), nullable=False
    )
    initiated_by_user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("user.id", ondelete="RESTRICT"), nullable=False
    )
    support_ticket: Mapped[str] = mapped_column(String(200), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[OwnershipRecoveryStatus] = mapped_column(
        SAEnum(OwnershipRecoveryStatus, name="ownership_recovery_status_enum", native_enum=False),
        nullable=False,
        default=OwnershipRecoveryStatus.pending,
        server_default="pending",
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# `AccountAuditEvent` lived here with one writer and no readers. Account history
# now goes to `shared.activity` with everything else — see the migration
# `d7f2b41c88a6` for why one log beats two.


class PlatformMembership(Base, IdMixin, TimestampMixin):
    """Internal support role for a Repkate operator.

    This is intentionally separate from ``Membership``. ``super_admin`` can see
    across all customer accounts; ``ops_*`` users require explicit
    ``OpsAccountAccess`` rows for each customer org/account they may support.
    """

    __tablename__ = "platform_membership"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_platform_membership_user"),
        Index("ix_platform_membership_role", "role"),
    )

    user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[PlatformRole] = mapped_column(
        SAEnum(PlatformRole, name="platform_role_enum", native_enum=False, validate_strings=True),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )


class OpsAccountAccess(Base, IdMixin, TimestampMixin):
    """Org/account visibility grant for non-super-admin ops users."""

    __tablename__ = "ops_account_access"
    __table_args__ = (
        UniqueConstraint("user_id", "account_id", name="uq_ops_account_access_user_account"),
        Index("ix_ops_account_access_account_user", "account_id", "user_id"),
    )

    user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    granted_by_user_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("user.id", ondelete="SET NULL"),
        nullable=True,
    )


class OAuthAccount(Base, IdMixin, TimestampMixin):
    """A linked social identity (Google, Microsoft, Apple) for a User.

    One row per provider per user. The same user can link multiple providers.
    ``(provider, provider_user_id)`` is globally unique.
    """

    __tablename__ = "oauth_account"
    __table_args__ = (
        UniqueConstraint("provider", "provider_user_id", name="uq_oauth_provider_user"),
    )

    user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[OAuthProvider] = mapped_column(
        SAEnum(OAuthProvider, name="oauth_provider_enum", native_enum=False, validate_strings=True),
        nullable=False,
    )
    provider_user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    _provider_email: Mapped[str | None] = mapped_column("provider_email", Text, nullable=True)
    provider_email_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    user: Mapped[User] = relationship("User", back_populates="oauth_accounts", lazy="raise")

    @property
    def provider_email(self) -> str | None:
        return pii_crypto.decrypt(self._provider_email)

    @provider_email.setter
    def provider_email(self, value: str | None) -> None:
        normalized = pii_crypto.normalize_email(value) if value is not None else None
        self._provider_email = pii_crypto.encrypt(normalized)
        self.provider_email_hash = pii_crypto.hash_lookup(normalized, normalizer="email")


class RefreshToken(Base, IdMixin, TimestampMixin):
    """Hashed refresh token stored server-side for revocation support.

    The raw token is returned to the client and never stored here. Only the
    SHA-256 hash is stored so a DB breach cannot replay tokens.
    ``revoked_at`` is set on logout / token rotation; NULL means active.
    """

    __tablename__ = "refresh_token"

    user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # SHA-256 hex of the raw token (64 chars)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship("User", back_populates="refresh_tokens", lazy="raise")


class OtpCode(Base, IdMixin, TimestampMixin):
    """Pending mobile OTP verification code.

    Raw OTP is never stored — only its bcrypt hash. SMS provider is TBD
    (MSG91 / Twilio / Kaleyra); the send path raises ``NotImplementedError``
    until the provider is wired up.
    """

    __tablename__ = "otp_code"

    _phone: Mapped[str] = mapped_column("phone", Text, nullable=False)
    phone_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def phone(self) -> str:
        value = pii_crypto.decrypt(self._phone)
        assert value is not None
        return value

    @phone.setter
    def phone(self, value: str) -> None:
        normalized = pii_crypto.normalize_phone(value)
        self._phone = pii_crypto.encrypt(normalized) or ""
        self.phone_hash = pii_crypto.hash_lookup(normalized, normalizer="phone") or ""


class AccountNotificationPrefs(Base, TimestampMixin):
    """Per-account notification preference toggles (one row per account, upserted)."""

    __tablename__ = "account_notification_prefs"

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    whatsapp_alerts: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    email_digest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    run_failure_alerts: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    input_required_alerts: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    # created_by / updated_by come from TimestampMixin (audit trail) — auto-stamped.


# Access/RBAC tables — moved here from the former authz_service (roles/permissions
# are identity definitions). Re-exported so importing ``user_service.models``
# registers them on ``Base.metadata`` (ORM relationship resolution + Alembic), and
# so the ``Membership.role_assignments`` relationship string resolves.
from .access_models import (  # noqa: E402
    MembershipRole,
    Permission,
    Role,
    RolePermission,
)

__all__ = ["MembershipRole", "Permission", "Role", "RolePermission"]
