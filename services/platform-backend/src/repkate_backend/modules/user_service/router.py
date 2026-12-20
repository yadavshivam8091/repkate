"""Auth routes.

Protected routes use ``CurrentUser`` to enforce authentication. Business logic
lives in ``AuthService``; this router only adapts HTTP concerns such as cookies
and optional invitation email delivery.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Cookie, Request, Response

from repkate_backend.core.logging import get_logger

from .constants import API_PREFIX, API_TAG
from .dependencies import (
    AccountAdmin,
    AccountOwner,
    AuthServiceDep,
    CurrentUser,
    PlatformSuperAdmin,
    RoleManager,
    RoleViewer,
)
from .schemas import (
    AccountDeletionOut,
    AccountOut,
    AccountUpdate,
    AuthMetadataOut,
    EmailVerificationConfirmOut,
    EmailVerificationConfirmRequest,
    EmailVerificationStartOut,
    EmailVerificationStartRequest,
    GrantPlatformRoleRequest,
    InvitationAcceptRequest,
    InvitationCleanupOut,
    InvitationCreate,
    InvitationCreatedOut,
    InvitationDeliveryOut,
    InvitationResendRequest,
    InvitationResolveOut,
    InvitationTokenRequest,
    LoginRequest,
    LogoutRequest,
    MemberDirectoryOut,
    MemberOut,
    MembershipOut,
    MembersRemovedOut,
    MemberUpdateRequest,
    MeOut,
    NotificationPrefsOut,
    NotificationPrefsUpdate,
    OAuthAuthorizeResponse,
    OAuthCallbackRequest,
    OwnershipRecoveryAccept,
    OwnershipRecoveryCreate,
    OwnershipRecoveryCreatedOut,
    PasswordChangeRequest,
    PasswordResetConfirmRequest,
    PasswordResetStartOut,
    PasswordResetStartRequest,
    PermissionOut,
    PlatformMembershipOut,
    RefreshRequest,
    RegisterRequest,
    RoleCreateRequest,
    RoleOut,
    SendOtpRequest,
    TokenPair,
    UserProfileOut,
    UserProfileUpdate,
    VerifyOtpRequest,
)

if TYPE_CHECKING:
    from .ports import NotificationSender


INVITATION_COOKIE = "repkate_invitation"
INVITATION_COOKIE_MAX_AGE = 7 * 24 * 60 * 60
log = get_logger(__name__)

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


@router.get("/metadata", response_model=AuthMetadataOut)
async def auth_metadata(current_user: CurrentUser, service: AuthServiceDep) -> AuthMetadataOut:
    return await service.get_auth_metadata(current_user.account_id)


@router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions(
    current_user: RoleViewer, service: AuthServiceDep
) -> list[PermissionOut]:
    return await service.list_permissions()


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(current_user: RoleViewer, service: AuthServiceDep) -> list[RoleOut]:
    return await service.list_roles(current_user.account_id)


@router.post("/roles", status_code=201, response_model=RoleOut)
async def create_role(
    body: RoleCreateRequest,
    current_user: RoleManager,
    service: AuthServiceDep,
) -> RoleOut:
    return await service.create_custom_role(
        current_user.account_id, current_user.user_id, body
    )


@router.post("/register", status_code=201)
async def register(body: RegisterRequest, service: AuthServiceDep) -> TokenPair:
    return await service.register(body)


@router.post(
    "/email-verification/start",
    status_code=202,
    response_model=EmailVerificationStartOut,
)
async def start_email_verification(
    body: EmailVerificationStartRequest,
    request: Request,
    service: AuthServiceDep,
) -> EmailVerificationStartOut:
    challenge, code = await service.start_email_verification(body)
    challenge.email_delivery_id = await _send_email_verification_code(request, body.email, code)
    return challenge


@router.post("/email-verification/confirm", response_model=EmailVerificationConfirmOut)
async def confirm_email_verification(
    body: EmailVerificationConfirmRequest,
    service: AuthServiceDep,
) -> EmailVerificationConfirmOut:
    return await service.confirm_email_verification(body)


@router.post(
    "/password-reset/start",
    status_code=202,
    response_model=PasswordResetStartOut,
)
async def start_password_reset(
    body: PasswordResetStartRequest,
    request: Request,
    service: AuthServiceDep,
) -> PasswordResetStartOut:
    """Always 202, for any email. See `AuthService.start_password_reset`."""
    challenge, code = await service.start_password_reset(body)
    if code is not None:
        challenge.email_delivery_id = await _send_password_reset_code(request, body.email, code)
    return challenge


@router.post("/password-reset/confirm", status_code=204)
async def confirm_password_reset(
    body: PasswordResetConfirmRequest,
    service: AuthServiceDep,
) -> None:
    """204, not a TokenPair: a reset revokes every session, so handing back a
    fresh one here would defeat the point. The client sends the user to log in."""
    await service.confirm_password_reset(body)


@router.post("/login")
async def login(body: LoginRequest, service: AuthServiceDep) -> TokenPair:
    return await service.login_with_password(body.email, body.password)


@router.post("/refresh")
async def refresh(body: RefreshRequest, service: AuthServiceDep) -> TokenPair:
    return await service.refresh_tokens(body.refresh_token)


@router.post("/logout", status_code=204)
async def logout(body: LogoutRequest, service: AuthServiceDep) -> None:
    await service.logout(body.refresh_token)


@router.get("/me")
async def me(current_user: CurrentUser, service: AuthServiceDep) -> MeOut:
    payload = await service.get_me(current_user.user_id)
    payload.permissions = sorted(current_user.permissions)
    return payload


@router.patch("/me/profile", response_model=UserProfileOut)
async def update_profile(
    body: UserProfileUpdate,
    current_user: CurrentUser,
    service: AuthServiceDep,
) -> UserProfileOut:
    return await service.update_profile(current_user.user_id, body)


@router.post("/me/password", status_code=204)
async def change_password(
    body: PasswordChangeRequest,
    current_user: CurrentUser,
    service: AuthServiceDep,
) -> None:
    """Change your own password. The reset-by-email flow stays for the
    signed-OUT case; this is the signed-in one, and it requires the current
    password so a stolen session cannot lock the owner out."""
    await service.change_password(current_user.user_id, body)


@router.patch("/me/account", response_model=AccountOut)
async def update_account(
    body: AccountUpdate,
    current_user: AccountAdmin,
    service: AuthServiceDep,
) -> AccountOut:
    """Account fields (company, GST, size, country). Admin-gated: these are
    account-wide, not personal."""
    return await service.update_account(current_user.account_id, body)


@router.post("/me/account/deletion-request", response_model=AccountDeletionOut)
async def request_account_deletion(
    current_user: AccountOwner,
    service: AuthServiceDep,
) -> AccountDeletionOut:
    """Flag the account for deletion. Owner-only, reversible, and it deletes
    nothing by itself — see the service."""
    return await service.request_account_deletion(
        current_user.account_id, current_user.user_id
    )


@router.delete("/me/account/deletion-request", response_model=AccountDeletionOut)
async def cancel_account_deletion(
    current_user: AccountOwner,
    service: AuthServiceDep,
) -> AccountDeletionOut:
    return await service.cancel_account_deletion(current_user.account_id)


@router.post("/members/remove-non-owners", response_model=MembersRemovedOut)
async def remove_non_owner_members(
    current_user: AccountOwner,
    service: AuthServiceDep,
) -> MembersRemovedOut:
    """Suspend every membership except owners and the caller. Owner-only."""
    return await service.remove_non_owner_members(
        current_user.account_id, current_user.user_id
    )


@router.post("/invitations", status_code=201, response_model=InvitationDeliveryOut)
async def create_invitation(
    body: InvitationCreate,
    request: Request,
    current_user: AccountAdmin,
    service: AuthServiceDep,
) -> InvitationDeliveryOut:
    invitation = await service.create_invitation(
        current_user.account_id, current_user.user_id, body
    )
    return InvitationDeliveryOut(
        invitation=invitation,
        email_delivery_id=await _send_invitation_email(
            request, current_user.account_id, invitation
        ),
    )


@router.post("/invitations/resend", status_code=201, response_model=InvitationDeliveryOut)
async def resend_invitation(
    body: InvitationResendRequest,
    request: Request,
    current_user: AccountAdmin,
    service: AuthServiceDep,
) -> InvitationDeliveryOut:
    invitation = await service.resend_invitation(
        current_user.account_id, current_user.user_id, body
    )
    return InvitationDeliveryOut(
        invitation=invitation,
        email_delivery_id=await _send_invitation_email(
            request, current_user.account_id, invitation
        ),
    )


@router.post("/invitations/session", response_model=InvitationResolveOut)
async def store_invitation_cookie(
    body: InvitationTokenRequest,
    request: Request,
    response: Response,
    service: AuthServiceDep,
) -> InvitationResolveOut:
    token = _require_invitation_token(body.token, None)
    resolved = await service.resolve_invitation(token)
    _set_invitation_cookie(response, request, token)
    return resolved


@router.post("/invitations/resolve", response_model=InvitationResolveOut)
async def resolve_invitation(
    body: InvitationTokenRequest,
    service: AuthServiceDep,
    invitation_cookie: Annotated[str | None, Cookie(alias=INVITATION_COOKIE)] = None,
) -> InvitationResolveOut:
    return await service.resolve_invitation(
        _require_invitation_token(body.token, invitation_cookie)
    )


@router.post("/invitations/accept", response_model=TokenPair)
async def accept_invitation(
    body: InvitationAcceptRequest,
    request: Request,
    response: Response,
    service: AuthServiceDep,
    invitation_cookie: Annotated[str | None, Cookie(alias=INVITATION_COOKIE)] = None,
) -> TokenPair:
    token_pair = await service.accept_invitation(
        body, _require_invitation_token(body.token, invitation_cookie)
    )
    _clear_invitation_cookie(response, request)
    return token_pair


@router.get("/members", response_model=list[MemberDirectoryOut])
async def list_members(
    current_user: CurrentUser, service: AuthServiceDep
) -> list[MemberDirectoryOut]:
    return await service.list_member_directory(
        current_user.account_id, viewer_role_key=current_user.role_key
    )


@router.get("/members/admin", response_model=list[MemberOut])
async def list_members_admin(
    current_user: AccountAdmin, service: AuthServiceDep
) -> list[MemberOut]:
    return await service.list_members(current_user.account_id)


@router.patch("/members/{membership_id}", response_model=MembershipOut)
async def update_member(
    membership_id: str,
    body: MemberUpdateRequest,
    current_user: AccountAdmin,
    service: AuthServiceDep,
) -> MembershipOut:
    return await service.update_member(
        current_user.account_id,
        membership_id,
        body,
        actor_user_id=current_user.user_id,
        actor_role=current_user.role,
    )


@router.post(
    "/internal/accounts/{account_id}/ownership-recovery",
    status_code=201,
    response_model=OwnershipRecoveryCreatedOut,
)
async def create_ownership_recovery(
    account_id: str,
    body: OwnershipRecoveryCreate,
    current_user: PlatformSuperAdmin,
    service: AuthServiceDep,
) -> OwnershipRecoveryCreatedOut:
    return await service.create_ownership_recovery(account_id, current_user.user_id, body)


@router.post("/internal/invitations/cleanup", response_model=InvitationCleanupOut)
async def cleanup_expired_invitations(
    current_user: PlatformSuperAdmin,
    service: AuthServiceDep,
) -> InvitationCleanupOut:
    return await service.cleanup_expired_invitations()


@router.get("/internal/platform-memberships", response_model=list[PlatformMembershipOut])
async def list_platform_memberships(
    current_user: PlatformSuperAdmin,
    service: AuthServiceDep,
) -> list[PlatformMembershipOut]:
    return await service.list_platform_memberships()


@router.post(
    "/internal/platform-memberships", status_code=201, response_model=PlatformMembershipOut
)
async def grant_platform_role(
    body: GrantPlatformRoleRequest,
    current_user: PlatformSuperAdmin,
    service: AuthServiceDep,
) -> PlatformMembershipOut:
    return await service.grant_platform_role(body.email, body.role)


@router.delete("/internal/platform-memberships/{user_id}", status_code=204)
async def revoke_platform_role(
    user_id: str,
    current_user: PlatformSuperAdmin,
    service: AuthServiceDep,
) -> None:
    await service.revoke_platform_role(user_id)


@router.post("/ownership-recovery/accept", status_code=204)
async def accept_ownership_recovery(
    body: OwnershipRecoveryAccept,
    current_user: CurrentUser,
    service: AuthServiceDep,
) -> None:
    await service.accept_ownership_recovery(current_user.user_id, body)


@router.get("/oauth/{provider}/authorize")
async def oauth_authorize(
    provider: str,
    service: AuthServiceDep,
    invitation_token: str | None = None,
) -> OAuthAuthorizeResponse:
    return service.get_oauth_authorize_url(provider, invitation_token=invitation_token)


@router.post("/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    body: OAuthCallbackRequest,
    service: AuthServiceDep,
) -> TokenPair:
    return await service.handle_oauth_callback(provider, body.code, body.state)


@router.post("/otp/send", status_code=202)
async def send_otp(body: SendOtpRequest, service: AuthServiceDep) -> None:
    await service.send_otp(body.phone)


@router.post("/otp/verify")
async def verify_otp(body: VerifyOtpRequest, service: AuthServiceDep) -> TokenPair:
    return await service.verify_otp_and_login(body.phone, body.code)


@router.get("/settings/notifications", response_model=NotificationPrefsOut)
async def get_notification_prefs(
    current_user: CurrentUser,
    service: AuthServiceDep,
) -> NotificationPrefsOut:
    return await service.get_notification_prefs(current_user.account_id)


@router.patch("/settings/notifications", response_model=NotificationPrefsOut)
async def update_notification_prefs(
    body: NotificationPrefsUpdate,
    current_user: CurrentUser,
    service: AuthServiceDep,
) -> NotificationPrefsOut:
    return await service.update_notification_prefs(current_user.account_id, body)


def _require_invitation_token(body_token: str | None, cookie_token: str | None) -> str:
    token = body_token or cookie_token
    if not token:
        from .exceptions import InvitationNotFoundError

        raise InvitationNotFoundError("Invitation token not found")
    return token


def _set_invitation_cookie(response: Response, request: Request, token: str) -> None:
    secure = getattr(request.app.state.settings, "app_env", "local") != "local"
    response.set_cookie(
        INVITATION_COOKIE,
        token,
        max_age=INVITATION_COOKIE_MAX_AGE,
        httponly=True,
        secure=secure,
        samesite="lax",
        path=API_PREFIX,
    )


def _clear_invitation_cookie(response: Response, request: Request) -> None:
    secure = getattr(request.app.state.settings, "app_env", "local") != "local"
    response.delete_cookie(INVITATION_COOKIE, secure=secure, samesite="lax", path=API_PREFIX)


async def _send_invitation_email(
    request: Request, account_id: str, invitation: InvitationCreatedOut
) -> str | None:
    # Structural port (see ports.NotificationSender) — identity never imports the
    # notification module; the wired service satisfies the protocol shape.
    notifications: NotificationSender | None = getattr(
        request.app.state, "_notification_service", None
    )
    if notifications is None:
        return None
    settings = request.app.state.settings
    invitation_url = (
        f"{settings.web_app_base_url.rstrip('/')}/invitations/accept"
        f"?token={invitation.invitation_token}"
    )
    return await notifications.send(
        account_id,
        channel="email",
        recipient=invitation.email,
        template_key="account_invitation",
        payload={
            "invitation_url": invitation_url,
            "role_id": invitation.role_id,
            "expires_at": invitation.expires_at.isoformat(),
        },
        idempotency_key=f"account_invitation:{invitation.id}",
    )


async def _send_email_verification_code(
    request: Request, email: str, code: str
) -> str | None:
    settings = request.app.state.settings
    notifications: NotificationSender | None = getattr(
        request.app.state, "_notification_service", None
    )
    if settings.app_env != "production" and (
        notifications is None or settings.notification_email_backend == "console"
    ):
        log.warning(
            "email_verification_code_dev",
            email=email,
            code=code,
            expires_in_minutes=15,
        )
    if notifications is None:
        return None
    return await notifications.send_transient_message(
        channel="email",
        recipient=email,
        template_key="email_verification",
        payload={
            "subject": "Verify your Repkate email",
            "text": (
                "Use this verification code to finish creating your "
                f"Repkate account: {code}\n\n"
                "This code expires in 15 minutes."
            ),
        },
        idempotency_key=f"email_verification:{email}",
    )


async def _send_password_reset_code(request: Request, email: str, code: str) -> str | None:
    settings = request.app.state.settings
    notifications: NotificationSender | None = getattr(
        request.app.state, "_notification_service", None
    )
    if settings.app_env != "production" and (
        notifications is None or settings.notification_email_backend == "console"
    ):
        log.warning(
            "password_reset_code_dev",
            email=email,
            code=code,
            expires_in_minutes=10,
        )
    if notifications is None:
        return None
    return await notifications.send_transient_message(
        channel="email",
        recipient=email,
        template_key="password_reset",
        payload={
            "subject": "Reset your Repkate password",
            "text": (
                f"Use this code to reset your Repkate password: {code}\n\n"
                "This code expires in 10 minutes. If you didn't ask for a "
                "reset, you can ignore this email — your password has not "
                "changed."
            ),
        },
        # Per-code, NOT per-email: `email_verification` reuses one key per
        # address, which would let a second reset request collapse into the
        # first delivery and mail a code the caller can no longer confirm.
        idempotency_key=f"password_reset:{email}:{code}",
    )
