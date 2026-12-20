"""Auth dependency aliases — import these in router.py, not the raw Depends forms."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Header, HTTPException, Query, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from jose import jwt as jose_jwt

from repkate_backend.common.audit_context import set_actor
from repkate_backend.core.config import Settings, get_settings

from .exceptions import PermissionDeniedError, TokenInvalidError
from .models import MemberRole
from .permissions import (
    MEMBER_INVITE,
    MEMBER_UPDATE,
    ROLE_CREATE,
    ROLE_VIEW,
    has_permission,
)

if TYPE_CHECKING:
    from .service import AuthService

# ---------------------------------------------------------------------------
# Scheme — tells Swagger UI where the login endpoint is (no logic here).
# ---------------------------------------------------------------------------

_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
_optional_oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login",
    auto_error=False,
)


# ---------------------------------------------------------------------------
# Auth claims — decoded from the Bearer JWT on every protected request.
# ---------------------------------------------------------------------------


@dataclass
class AuthClaims:
    """Decoded, validated JWT access-token claims."""

    user_id: str
    account_id: str
    membership_id: str = ""
    role_id: str = ""
    role_key: str = "member"
    permissions: frozenset[str] = field(default_factory=frozenset)
    #: Raw Bearer access token, kept so services can forward it to downstream APIs.
    access_token: str = ""

    @property
    def role(self) -> MemberRole:
        try:
            return MemberRole(self.role_key)
        except ValueError:
            return MemberRole.member

    def has_permission(self, permission: str) -> bool:
        return has_permission(self.permissions, permission)


async def get_current_user(
    request: Request,
    token: Annotated[str, Depends(_oauth2_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthClaims:
    """Validate the Bearer JWT and return its claims (stateless — no DB call)."""
    return await resolve_current_user_from_token(request, token, settings)


async def resolve_current_user_from_token(
    request: Request,
    token: str,
    settings: Settings,
) -> AuthClaims:
    """Validate an access token and resolve the same claims as ``get_current_user``."""
    try:
        payload = jose_jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
        user_id: str | None = payload.get("sub")
        account_id: str | None = payload.get("account_id")
        token_type: str | None = payload.get("type")
        if not user_id or not account_id or token_type != "access":
            raise TokenInvalidError("Token is missing required claims")
        service = get_auth_service(request)
        membership = await service.get_active_membership(user_id, account_id)
        # Bind the audit actor for this request task.
        set_actor(user_id)
        permissions = await service.list_membership_permission_keys(membership.id)
        return AuthClaims(
            user_id=user_id,
            account_id=account_id,
            membership_id=membership.id,
            role_id=_membership_role_id(membership),
            role_key=_membership_role_key(membership),
            permissions=permissions,
            access_token=token,
        )
    except JWTError as exc:
        raise TokenInvalidError("Invalid or expired access token") from exc


def _not_authenticated() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user_for_event_stream(
    request: Request,
    header_token: Annotated[str | None, Depends(_optional_oauth2_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: str | None = Header(default=None, alias="Authorization"),
    access_token: str | None = Query(default=None),
) -> AuthClaims:
    """Authenticate browser SSE requests with a query token only when no header exists."""
    if authorization is not None:
        if header_token is None:
            raise _not_authenticated()
        return await resolve_current_user_from_token(request, header_token, settings)
    if not access_token:
        raise _not_authenticated()
    return await resolve_current_user_from_token(request, access_token, settings)


# ---------------------------------------------------------------------------
# Service getter — reads the singleton placed on app.state by UserServiceModule.register()
# ---------------------------------------------------------------------------


def get_auth_service(request: Request) -> AuthService:
    return request.app.state._auth_service  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------
# Type aliases — the only thing router.py should import from here.
# ---------------------------------------------------------------------------

#: Inject the authenticated caller's claims.  Raises 401 if the token is absent/invalid.
CurrentUser = Annotated[AuthClaims, Depends(get_current_user)]
EventStreamCurrentUser = Annotated[AuthClaims, Depends(get_current_user_for_event_stream)]


async def require_account_admin(current_user: CurrentUser) -> AuthClaims:
    if not (
        current_user.has_permission(MEMBER_INVITE)
        or current_user.has_permission(MEMBER_UPDATE)
    ):
        raise PermissionDeniedError("Account administrator permission is required")
    return current_user


async def require_account_owner(current_user: CurrentUser) -> AuthClaims:
    if current_user.role_key != "owner":
        raise PermissionDeniedError("Account owner permission is required")
    return current_user


async def require_role_viewer(current_user: CurrentUser) -> AuthClaims:
    if not current_user.has_permission(ROLE_VIEW):
        raise PermissionDeniedError("Role view permission is required")
    return current_user


async def require_role_manager(current_user: CurrentUser) -> AuthClaims:
    if not current_user.has_permission(ROLE_CREATE):
        raise PermissionDeniedError("Role create permission is required")
    return current_user


def _membership_role_id(membership: object) -> str:
    assignments = getattr(membership, "role_assignments", [])
    if assignments:
        return str(assignments[0].role_id)
    return ""


def _membership_role_key(membership: object) -> str:
    assignments = getattr(membership, "role_assignments", [])
    if not assignments:
        return "member"
    role = getattr(assignments[0], "role", None)
    return str(getattr(role, "key", "custom"))


async def require_platform_super_admin(
    current_user: CurrentUser, request: Request
) -> AuthClaims:
    if not await get_auth_service(request).is_platform_super_admin(current_user.user_id):
        raise PermissionDeniedError("Platform super administrator permission is required")
    return current_user


async def require_platform_ops(current_user: CurrentUser, request: Request) -> AuthClaims:
    """Any active internal role — super_admin down to ops_viewer. Read access to
    platform-wide ops tooling; account-scoped data still needs OpsAccountAccess."""
    if not await get_auth_service(request).get_platform_role(current_user.user_id):
        raise PermissionDeniedError("Platform ops access is required")
    return current_user


AccountAdmin = Annotated[AuthClaims, Depends(require_account_admin)]
AccountOwner = Annotated[AuthClaims, Depends(require_account_owner)]
RoleViewer = Annotated[AuthClaims, Depends(require_role_viewer)]
RoleManager = Annotated[AuthClaims, Depends(require_role_manager)]
PlatformSuperAdmin = Annotated[AuthClaims, Depends(require_platform_super_admin)]
PlatformOps = Annotated[AuthClaims, Depends(require_platform_ops)]

#: Inject the AuthService singleton (no DB hit, reads from app.state).
AuthServiceDep = Annotated["AuthService", Depends(get_auth_service)]
