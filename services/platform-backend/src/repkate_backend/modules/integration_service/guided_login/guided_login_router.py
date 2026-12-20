"""Connect routes — guided portal login sessions."""

from __future__ import annotations

import secrets
from typing import Annotated
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from repkate_backend.core.config import Settings, get_settings
from repkate_backend.modules.integration_service.connections.router import (
    ConnectionServiceDep,
)
from repkate_backend.modules.integration_service.connections.service import (
    ConnectionEngineError,
)
from repkate_backend.modules.user_service.dependencies import CurrentUser

from .guided_login_constants import (
    API_PREFIX,
    API_TAG,
)
from .guided_login_dependencies import (
    ConnectServiceDep,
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

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])
runtime_router = APIRouter(prefix="/api/v1/runtime", tags=["runtime"])


class OAuthInitiateRequest(BaseModel):
    provider_ref: str = Field(..., min_length=1)
    credential_name: str = Field(..., min_length=1, max_length=200)
    # redirect_uri is NOT accepted from the client — it is read from settings
    # so the registered URL can never be spoofed by the caller.


class OAuthInitiateResponse(BaseModel):
    auth_url: str
    state: str


async def require_runtime_guided_login_access(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> Settings:
    """Authenticate the account runtime without accepting workflow-supplied secrets."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(
        token,
        settings.runtime_api_token,
    ):
        raise HTTPException(status_code=401, detail="Invalid runtime token")
    return settings


@router.post("/oauth/initiate", response_model=OAuthInitiateResponse)
async def initiate_oauth(
    body: OAuthInitiateRequest,
    current_user: CurrentUser,
    connections: ConnectionServiceDep,
) -> OAuthInitiateResponse:
    try:
        begun = await connections.begin_connection(
            current_user.account_id, _connector_name(body.provider_ref)
        )
    except ConnectionEngineError as exc:
        # The compatibility endpoint keeps its historic HTTP contract.  New
        # clients should use /accounts/{id}/connections/{connector}/begin.
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if begun.authorize_url is None:
        raise HTTPException(status_code=400, detail="Unsupported OAuth2 provider")
    state = _query_value(begun.authorize_url, "state")
    assert state is not None
    return OAuthInitiateResponse(auth_url=begun.authorize_url, state=state)


@router.get("/oauth/callback")
async def oauth_callback(
    settings: Annotated[Settings, Depends(get_settings)],
    code: str | None = None,
    spapi_oauth_code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if error is not None:
        return _oauth_error_redirect(settings, error)
    if state is None:
        return _oauth_error_redirect(settings, "missing_state")
    authorization_code = _callback_code(code, spapi_oauth_code)
    if authorization_code is None:
        return _oauth_error_redirect(settings, "missing_code")

    # Opaque state is verified and consumed by the generic complete endpoint.
    # This callback is retained only for OAuth providers registered against the
    # old URL; it forwards the short-lived authorization code to the frontend.
    return RedirectResponse(
        _append_query(
            _frontend_integrations_url(settings),
            {"oauth_code": authorization_code, "oauth_state": state},
        )
    )


def _oauth_error_redirect(settings: Settings, error: str) -> RedirectResponse:
    return RedirectResponse(
        _append_query(_frontend_integrations_url(settings), {"oauth_error": error})
    )


def _frontend_integrations_url(settings: Settings) -> str:
    frontend_url = getattr(settings, "frontend_url", None)
    if isinstance(frontend_url, str) and frontend_url:
        return f"{frontend_url.rstrip('/')}/integrations"
    return "/integrations"


def _append_query(url: str, params: dict[str, str]) -> str:
    parts = urlsplit(url)
    query_items = parse_qsl(parts.query, keep_blank_values=True)
    query_items.extend(params.items())
    query = urlencode(query_items)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def _connector_name(provider_ref: str) -> str:
    return provider_ref.removeprefix("connector_ref:")


def _query_value(url: str, key: str) -> str | None:
    return dict(parse_qsl(urlsplit(url).query, keep_blank_values=True)).get(key)


def _callback_code(code: str | None, spapi_oauth_code: str | None) -> str | None:
    """Normalize provider callback fields to the frontend's generic code field."""
    return code or spapi_oauth_code


@router.get("/profiles", response_model=list[ProfileOut])
async def list_profiles(
    current_user: CurrentUser,
    service: ConnectServiceDep,
) -> list[ProfileOut]:
    """User-facing browser profiles — completed guided-login sessions that captured a profile."""
    return await service.list_profiles(current_user.account_id)


@router.post("/sessions", status_code=201, response_model=ConnectSessionOut)
async def create_session(
    body: ConnectSessionCreate,
    current_user: CurrentUser,
    service: ConnectServiceDep,
) -> ConnectSessionOut:
    return await service.start_session(current_user.account_id, body)


@router.get("/sessions", response_model=list[ConnectSessionOut])
async def list_sessions(
    current_user: CurrentUser,
    service: ConnectServiceDep,
) -> list[ConnectSessionOut]:
    return await service.list_sessions(current_user.account_id)


@router.get("/sessions/{session_id}", response_model=ConnectSessionOut)
async def get_session(
    session_id: str,
    current_user: CurrentUser,
    service: ConnectServiceDep,
) -> ConnectSessionOut:
    return await service.get_session(session_id, current_user.account_id)


@router.post("/sessions/{session_id}/complete", response_model=ConnectSessionOut)
async def complete_session(
    session_id: str,
    body: ConnectSessionComplete,
    current_user: CurrentUser,
    service: ConnectServiceDep,
) -> ConnectSessionOut:
    return await service.complete_session(session_id, current_user.account_id, body)


@router.post("/sessions/{session_id}/takeover/complete", response_model=ConnectSessionOut)
async def complete_takeover(
    session_id: str,
    current_user: CurrentUser,
    service: ConnectServiceDep,
) -> ConnectSessionOut:
    return await service.complete_takeover(session_id, current_user.account_id)


@router.post("/sessions/{session_id}/expire", status_code=204)
async def expire_session(
    session_id: str,
    current_user: CurrentUser,
    service: ConnectServiceDep,
) -> None:
    await service.expire_session(session_id, current_user.account_id)


@runtime_router.get(
    "/accounts/{account_id}/guided-login/sessions/pending",
    response_model=list[ConnectSessionOut],
)
async def runtime_list_pending_sessions(
    account_id: str,
    service: ConnectServiceDep,
    _runtime_auth: Annotated[Settings, Depends(require_runtime_guided_login_access)],
) -> list[ConnectSessionOut]:
    """Pending sessions for the runtime to discover and claim."""
    _ = _runtime_auth
    return await service.list_pending_sessions(account_id)


@runtime_router.post(
    "/accounts/{account_id}/guided-login/sessions/{session_id}/claim",
    response_model=ConnectSessionOut,
)
async def runtime_claim_session(
    account_id: str,
    session_id: str,
    service: ConnectServiceDep,
    _runtime_auth: Annotated[Settings, Depends(require_runtime_guided_login_access)],
) -> ConnectSessionOut:
    """Atomically claim a pending session (pending → active).

    Returns 404 if the session doesn't exist or has already been claimed by
    another worker. The runtime should call this before ``setup-command`` to
    prevent double-execution.
    """
    _ = _runtime_auth
    return await service.claim_session(session_id, account_id)


@runtime_router.get(
    "/accounts/{account_id}/guided-login/sessions/{session_id}/setup-command",
    response_model=GuidedLoginSetupCommandOut,
)
async def runtime_guided_login_setup_command(
    account_id: str,
    session_id: str,
    service: ConnectServiceDep,
    settings: Annotated[Settings, Depends(require_runtime_guided_login_access)],
) -> GuidedLoginSetupCommandOut:
    return await service.runtime_setup_command(
        session_id,
        account_id,
        workspace_root=settings.runtime_workspace_root,
    )


@runtime_router.post(
    "/accounts/{account_id}/guided-login/sessions/{session_id}/takeover/start",
    response_model=GuidedLoginTakeoverOut,
)
async def runtime_guided_login_takeover_start(
    account_id: str,
    session_id: str,
    service: ConnectServiceDep,
    _runtime_auth: Annotated[Settings, Depends(require_runtime_guided_login_access)],
) -> GuidedLoginTakeoverOut:
    _ = _runtime_auth
    return await service.runtime_start_takeover(session_id, account_id)


@runtime_router.get(
    "/accounts/{account_id}/guided-login/sessions/{session_id}/takeover/status",
    response_model=GuidedLoginTakeoverOut,
)
async def runtime_guided_login_takeover_status(
    account_id: str,
    session_id: str,
    service: ConnectServiceDep,
    _runtime_auth: Annotated[Settings, Depends(require_runtime_guided_login_access)],
) -> GuidedLoginTakeoverOut:
    _ = _runtime_auth
    return await service.runtime_takeover_status(session_id, account_id)


@runtime_router.post(
    "/accounts/{account_id}/guided-login/sessions/{session_id}/profile/complete",
    response_model=BrowserProfileSavedOut,
)
async def runtime_guided_login_profile_complete(
    account_id: str,
    session_id: str,
    body: GuidedLoginProfileCompleteIn,
    service: ConnectServiceDep,
    _runtime_auth: Annotated[Settings, Depends(require_runtime_guided_login_access)],
) -> BrowserProfileSavedOut:
    _ = _runtime_auth
    return await service.runtime_complete_profile(session_id, account_id, body)


@runtime_router.get(
    "/accounts/{account_id}/browser-profiles/{profile_ref}/lease",
    response_model=BrowserProfileLeaseOut,
)
async def runtime_browser_profile_lease(
    account_id: str,
    profile_ref: str,
    service: ConnectServiceDep,
    _runtime_auth: Annotated[Settings, Depends(require_runtime_guided_login_access)],
) -> BrowserProfileLeaseOut:
    _ = _runtime_auth
    return await service.runtime_lease_profile(profile_ref, account_id)


@runtime_router.post(
    "/accounts/{account_id}/browser-profiles/{profile_ref}/snapshot",
    response_model=BrowserProfileLeaseOut,
)
async def runtime_browser_profile_snapshot(
    account_id: str,
    profile_ref: str,
    body: BrowserProfileSnapshotIn,
    service: ConnectServiceDep,
    _runtime_auth: Annotated[Settings, Depends(require_runtime_guided_login_access)],
) -> BrowserProfileLeaseOut:
    _ = _runtime_auth
    return await service.runtime_save_profile_snapshot(profile_ref, account_id, body)
