"""Auth module exceptions."""

from __future__ import annotations

from repkate_backend.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
    UnauthorizedError,
)


class GoneError(AppError):
    status_code = 410
    code = "gone"


class AccountNotFoundError(NotFoundError):
    code = "account_not_found"


class AccountInactiveError(ForbiddenError):
    code = "account_inactive"


class UserNotFoundError(NotFoundError):
    code = "user_not_found"


class AccountAlreadyExistsError(ConflictError):
    code = "account_already_exists"


class EmailAlreadyInUseError(ConflictError):
    code = "email_already_in_use"


class PhoneAlreadyInUseError(ConflictError):
    code = "phone_already_in_use"


class InvalidCredentialsError(UnauthorizedError):
    code = "invalid_credentials"


class UserInactiveError(ForbiddenError):
    code = "user_inactive"


class MembershipInactiveError(ForbiddenError):
    code = "membership_inactive"


class PermissionDeniedError(ForbiddenError):
    code = "permission_denied"


class InvitationNotFoundError(NotFoundError):
    code = "invitation_not_found"


class InvitationUnavailableError(GoneError):
    code = "invitation_unavailable"


class InvitationEmailMismatchError(ForbiddenError):
    code = "invite_email_mismatch"


class AccountMembershipConflictError(ConflictError):
    code = "account_membership_conflict"


class InvitationRateLimitError(RateLimitError):
    code = "invitation_rate_limited"


class TokenExpiredError(UnauthorizedError):
    code = "token_expired"


class TokenInvalidError(UnauthorizedError):
    code = "token_invalid"


class EmailNotVerifiedError(ForbiddenError):
    code = "email_not_verified"


class OAuthProviderNotConfiguredError(ForbiddenError):
    code = "oauth_provider_not_configured"


class OAuthProviderError(UnauthorizedError):
    code = "oauth_provider_error"


class OtpExpiredError(UnauthorizedError):
    code = "otp_expired"


class OtpInvalidError(UnauthorizedError):
    code = "otp_invalid"
