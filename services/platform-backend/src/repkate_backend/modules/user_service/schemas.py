"""Auth request/response Pydantic schemas.

Enums are imported from ``models`` (single source of truth).
All inputs are validated and normalised here before reaching the service.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import AccountStatus, AccountType, CompanySize, MembershipStatus, PlatformRole

# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    """Full registration form — email/password flow."""

    account_type: AccountType
    email: EmailStr
    phone: str | None = None
    country: str = Field(default="IN", min_length=2, max_length=2, description="ISO 3166-1 alpha-2")
    password: str = Field(min_length=8)
    terms_accepted: bool
    email_verification_token: str | None = Field(default=None, min_length=32)

    # Individual-only (required when account_type == individual)
    first_name: str | None = Field(None, max_length=100)
    last_name: str | None = Field(None, max_length=100)

    # Business-only (required when account_type == business)
    company_name: str | None = Field(None, max_length=200)
    company_size: CompanySize | None = None
    # Optional even for businesses — collected prominently but not a blocker
    gst_number: str | None = None

    @field_validator("email")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        return v.lower().strip()

    @field_validator("country")
    @classmethod
    def normalise_country(cls, v: str) -> str:
        return v.upper().strip()

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = re.sub(r"[\s\-\(\)]", "", v)
        if not re.match(r"^\+?[1-9]\d{6,14}$", cleaned):
            raise ValueError("Invalid phone number. Use international format, e.g. +919876543210")
        return cleaned

    @field_validator("gst_number")
    @classmethod
    def validate_gst(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.upper().strip()
        # Standard GST format: 2-digit state code + 10-char PAN + 1 entity + Z + 1 checksum
        if not re.match(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", v):
            raise ValueError("Invalid GST number. Expected 15-char format, e.g. 27AAPFU0939F1ZV")
        return v

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        errors = []
        if len(v) < 8:
            errors.append("at least 8 characters")
        if not any(c.isupper() for c in v):
            errors.append("at least one uppercase letter")
        if not any(c.islower() for c in v):
            errors.append("at least one lowercase letter")
        if not any(c.isdigit() for c in v):
            errors.append("at least one digit")
        if errors:
            raise ValueError(f"Password must contain: {', '.join(errors)}")
        return v

    @model_validator(mode="after")
    def validate_account_type_fields(self) -> Self:
        if not self.terms_accepted:
            raise ValueError("You must accept the terms of service to register")
        if self.account_type == AccountType.individual:
            if not self.first_name or not self.last_name:
                raise ValueError("first_name and last_name are required for individual accounts")
        elif self.account_type == AccountType.organization and not self.company_name:
            raise ValueError("company_name is required for business accounts")
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("email")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        return v.lower().strip()


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str


class OAuthCallbackRequest(BaseModel):
    """Code + state from the provider's redirect, forwarded by the frontend."""

    code: str
    state: str
    # Apple sends the user's name only on the very first login (form_post body)
    apple_user_json: str | None = None


class SendOtpRequest(BaseModel):
    phone: str

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        cleaned = re.sub(r"[\s\-\(\)]", "", v)
        if not re.match(r"^\+?[1-9]\d{6,14}$", cleaned):
            raise ValueError("Invalid phone number. Use international format, e.g. +919876543210")
        return cleaned


class VerifyOtpRequest(BaseModel):
    phone: str
    code: str


class EmailVerificationStartRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        return v.lower().strip()


class EmailVerificationStartOut(BaseModel):
    verification_token: str
    expires_at: datetime
    email_delivery_id: str | None = None


class EmailVerificationConfirmRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6)
    verification_token: str = Field(min_length=32)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        return v.lower().strip()

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        if not v.isdigit():
            raise ValueError("Verification code must contain only digits")
        return v


class EmailVerificationConfirmOut(BaseModel):
    registration_token: str


# ---------------------------------------------------------------------------
# Password reset — same two-step shape as email verification (challenge JWT +
# 6-digit code), so there is no new table and no server-side code store.
# ---------------------------------------------------------------------------


class PasswordResetStartRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        return v.lower().strip()


class PasswordResetStartOut(BaseModel):
    """Returned for ANY email, known or not — see the service for why."""

    reset_token: str
    expires_at: datetime
    email_delivery_id: str | None = None


class PasswordResetConfirmRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6)
    reset_token: str = Field(min_length=32)
    # Same floor as RegisterRequest — a reset must not be a way to set a
    # weaker password than registration allows.
    new_password: str = Field(min_length=8)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        return v.lower().strip()

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        if not v.isdigit():
            raise ValueError("Reset code must contain only digits")
        return v


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class TokenPair(BaseModel):
    """Issued on login / registration / OAuth callback."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    # Seconds until the access token expires (client should refresh before this)
    expires_in: int
    # True on first-ever OAuth signup; signals the frontend to show onboarding
    is_new_user: bool = False


class OAuthAuthorizeResponse(BaseModel):
    """Returned by GET /oauth/{provider}/authorize — frontend redirects user here."""

    authorization_url: str
    state: str


class MetadataOptionOut(BaseModel):
    value: str
    label: str
    description: str | None = None
    key: str | None = None


class AuthMetadataOut(BaseModel):
    account_types: list[MetadataOptionOut]
    member_roles: list[MetadataOptionOut]
    invitation_roles: list[MetadataOptionOut]
    membership_statuses: list[MetadataOptionOut]


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    key: str
    category: str
    label: str
    description: str
    is_dangerous: bool
    sort_order: int


class RoleCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(min_length=1, max_length=500)
    permission_keys: list[str] = Field(min_length=1, max_length=100)

    @field_validator("name", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("permission_keys")
    @classmethod
    def dedupe_permission_keys(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for key in value:
            normalized = key.strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                result.append(normalized)
        if not result:
            raise ValueError("Select at least one permission")
        return result


class RoleOut(BaseModel):
    id: str
    key: str
    name: str
    description: str
    is_system: bool
    is_editable: bool
    sort_order: int
    permission_keys: list[str]


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_type: str
    status: AccountStatus
    email: str
    phone: str | None = None
    country: str
    is_email_verified: bool
    is_phone_verified: bool
    company_name: str | None = None
    company_size: str | None = None
    gst_number: str | None = None
    created_at: datetime


class UserProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    avatar_ref: str | None = None
    timezone: str


class UserProfileUpdate(BaseModel):
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    avatar_ref: str | None = Field(default=None, max_length=500)
    timezone: str | None = Field(default=None, min_length=1, max_length=100)


class PasswordChangeRequest(BaseModel):
    """Change the password of the SIGNED-IN user.

    Distinct from the reset flow: that one proves identity with an emailed code
    because the user cannot sign in. Here the session already proves it, so the
    current password is the second factor against a stolen session.
    """

    current_password: str = Field(min_length=1)
    # Same floor as registration and reset — a change must not be a route to a
    # weaker password than either of those allows.
    new_password: str = Field(min_length=8)


class AccountUpdate(BaseModel):
    """Account fields an admin may edit.

    Deliberately omits email, phone and status: those have their own verified
    flows (email verification, OTP, deletion request) and must not be settable
    by a plain PATCH.
    """

    company_name: str | None = Field(default=None, max_length=200)
    company_size: str | None = Field(default=None, max_length=20)
    gst_number: str | None = Field(default=None, max_length=20)
    country: str | None = Field(default=None, min_length=2, max_length=2)


class AccountDeletionOut(BaseModel):
    """State of a pending deletion request — the UI shows the grace window."""

    model_config = ConfigDict(from_attributes=True)

    status: AccountStatus
    deletion_requested_at: datetime | None = None


class MembersRemovedOut(BaseModel):
    """How many memberships a bulk revoke actually touched."""

    removed: int


class MembershipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    user_id: str
    role_id: str
    role_key: str
    status: MembershipStatus
    joined_at: datetime | None


class MemberOut(BaseModel):
    membership: MembershipOut
    email: str
    profile: UserProfileOut | None = None


class MemberDirectoryOut(BaseModel):
    membership_id: str
    user_id: str
    role_id: str
    role_key: str
    first_name: str | None = None
    last_name: str | None = None
    avatar_ref: str | None = None
    email: str | None = None
    status: MembershipStatus | None = None


class MeOut(BaseModel):
    """Full current-user response including their account details."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    is_active: bool
    account: AccountOut
    profile: UserProfileOut
    membership: MembershipOut
    permissions: list[str] = Field(default_factory=list)
    created_at: datetime
    #: None for an ordinary customer — only set for internal Repkate operators.
    platform_role: str | None = None


class PlatformMembershipOut(BaseModel):
    """One internal operator's ops role, for the platform-admin roster."""

    model_config = ConfigDict(from_attributes=True)

    user_id: str
    email: str
    role: str
    is_active: bool


class GrantPlatformRoleRequest(BaseModel):
    email: str
    role: PlatformRole


class InvitationCreate(BaseModel):
    email: EmailStr
    role_id: str | None = None

    @field_validator("email")
    @classmethod
    def normalize_invitation_email(cls, value: str) -> str:
        return value.lower().strip()

class InvitationCreatedOut(BaseModel):
    id: str
    email: str
    role_id: str
    expires_at: datetime
    invitation_token: str


class InvitationDeliveryOut(BaseModel):
    invitation: InvitationCreatedOut
    email_delivery_id: str | None = None


class InvitationResolveOut(BaseModel):
    invitation_id: str
    account_id: str
    organization_name: str
    email: str
    role_id: str
    expires_at: datetime


class InvitationTokenRequest(BaseModel):
    token: str | None = Field(default=None, min_length=32)


class InvitationAcceptRequest(BaseModel):
    token: str | None = Field(default=None, min_length=32)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8)

    @field_validator("password")
    @classmethod
    def validate_invitation_password(cls, value: str) -> str:
        if not any(char.isupper() for char in value):
            raise ValueError("Password must include an uppercase letter")
        if not any(char.islower() for char in value):
            raise ValueError("Password must include a lowercase letter")
        if not any(char.isdigit() for char in value):
            raise ValueError("Password must include a digit")
        return value


class InvitationResendRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_resend_email(cls, value: str) -> str:
        return value.lower().strip()


class InvitationCleanupOut(BaseModel):
    scrubbed: int


class MemberUpdateRequest(BaseModel):
    role_id: str | None = None
    status: MembershipStatus | None = None


class OwnershipRecoveryCreate(BaseModel):
    target_membership_id: str = Field(min_length=1, max_length=80)
    support_ticket: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=10, max_length=1000)


class OwnershipRecoveryCreatedOut(BaseModel):
    id: str
    account_id: str
    target_membership_id: str
    expires_at: datetime
    recovery_token: str


class OwnershipRecoveryAccept(BaseModel):
    token: str = Field(min_length=32)


class NotificationPrefsOut(BaseModel):
    whatsapp_alerts: bool = False
    email_digest: bool = False
    run_failure_alerts: bool = True
    input_required_alerts: bool = True


class NotificationPrefsUpdate(BaseModel):
    whatsapp_alerts: bool | None = None
    email_digest: bool | None = None
    run_failure_alerts: bool | None = None
    input_required_alerts: bool | None = None
