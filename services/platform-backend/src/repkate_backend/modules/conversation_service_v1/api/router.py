"""Conversation Service V1 — API router.

One endpoint per phase. Grows with the module.
"""

from __future__ import annotations

from contextlib import aclosing
from typing import cast

from ag_ui.core import RunAgentInput, UserMessage
from fastapi import APIRouter, Depends, Query, Request
from fastapi import status as http_status
from pydantic_ai.ui.ag_ui import AGUIAdapter, AGUIEventStream
from starlette.responses import StreamingResponse

from repkate_backend.common.pagination import Page, PageParams
from repkate_backend.core.config import get_settings
from repkate_backend.modules.user_service.authz.dependencies import get_authz_service
from repkate_backend.modules.user_service.dependencies import CurrentUser

from ..chat_engine.chat_runtime import ChatRuntime
from ..exceptions import MessageTooLargeError
from ..repository import ConversationRepository
from ..schemas import MessageOut, SessionCreate, SessionOut
from ..services.conversation_service import ConversationService

router = APIRouter(prefix="/api/v1/conversations", tags=["conversation_v1"])


def _repo(request: Request) -> ConversationRepository:
    return cast(ConversationRepository, request.app.state._conversation_repository)


def _service(request: Request) -> ConversationService:
    """The service the module already assembled at startup.

    This used to rebuild one per request from `app.state`, which silently dropped
    anything the module wired that wasn't re-listed here. One instance means a
    dependency added in `module.py` reaches the endpoint by existing, not by
    being remembered in two places.
    """
    return cast(ConversationService, request.app.state._conversation_v1_service)


async def _read_capped_body(request: Request, limit: int) -> bytes:
    """The request body, refused as soon as it passes `limit` bytes."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise MessageTooLargeError("That request is too large.")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise MessageTooLargeError("That request is too large.")
    return bytes(body)


def _latest_user_text(run_input: RunAgentInput) -> str:
    for message in reversed(run_input.messages):
        if isinstance(message, UserMessage) and isinstance(message.content, str):
            return message.content
    return ""


# ── API 2: GET /sessions ─────────────────────────────


@router.get("/sessions")
async def list_sessions(
    current_user: CurrentUser,
    service: ConversationService = Depends(_service),
) -> list[SessionOut]:
    sessions = await service.list_sessions(current_user.user_id, current_user.account_id)
    return [SessionOut.model_validate(s) for s in sessions]


# ── API 3: POST /sessions ─────────────────────────────


@router.post("/sessions", status_code=http_status.HTTP_201_CREATED)
async def create_session(
    body: SessionCreate,
    current_user: CurrentUser,
    service: ConversationService = Depends(_service),
) -> SessionOut:
    session = await service.create_session(
        current_user.user_id, current_user.account_id, body
    )
    return SessionOut.model_validate(session)


# ── API 4: GET /sessions/{id} ─────────────────────────


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str,
    current_user: CurrentUser,
    service: ConversationService = Depends(_service),
) -> SessionOut:
    session = await service.get_session(current_user.user_id, current_user.account_id, session_id)
    return SessionOut.model_validate(session)


# ── API 5: GET /sessions/{id}/messages ────────────────


@router.get("/sessions/{session_id}/messages")
async def list_messages(
    session_id: str,
    current_user: CurrentUser,
    service: ConversationService = Depends(_service),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> Page[MessageOut]:
    return await service.list_messages(
        current_user.user_id,
        current_user.account_id,
        session_id,
        page_params=PageParams(cursor=cursor, limit=limit),
    )


# ── API 6: GET /sessions/workflow/{workflow_id} ───────


@router.get("/sessions/workflow/{workflow_id}")
async def get_workflow_session(
    workflow_id: str,
    current_user: CurrentUser,
    request: Request,
    service: ConversationService = Depends(_service),
) -> SessionOut:
    authz = get_authz_service(request)
    await authz.require_workflow_access(current_user, workflow_id)
    session = await service.get_or_create_workflow_session(
        current_user.user_id, current_user.account_id, workflow_id,
    )
    return SessionOut.model_validate(session)


# ── API 6b: GET /sessions/app/{app_id} ────────────────


@router.get("/sessions/app/{app_id}/session")
async def get_app_session(
    app_id: str,
    current_user: CurrentUser,
    service: ConversationService = Depends(_service),
) -> SessionOut:
    """The app's own chat, get-or-created — the counterpart of
    `/sessions/workflow/{workflow_id}`. One conversation per app per user, so
    reopening an app returns to it instead of starting a blank thread."""
    row = await service.get_or_create_app_session(
        current_user.user_id, current_user.account_id, app_id,
    )
    return SessionOut.model_validate(row)


@router.get("/sessions/app/{app_id}")
async def list_app_workflow_sessions(
    app_id: str,
    current_user: CurrentUser,
    service: ConversationService = Depends(_service),
) -> list[SessionOut]:
    """Open workflow-scoped sessions that BELONG to this app — the dedupe set
    for "set this up": the client resumes one of these instead of spawning a
    twin. Scoped to the caller's own sessions, so no separate app authz."""
    sessions = await service.list_app_workflow_sessions(
        current_user.user_id, current_user.account_id, app_id,
    )
    return [SessionOut.model_validate(s) for s in sessions]


# ── API 7: POST /{scope}/sessions/{id}/chat — streamed chat turn (AG-UI) ─────
#
# One route per conversation scope. A workflow chat and an app chat share the
# session table and the wire format, but not their turn logic (`chat_engine/turns`),
# so each has its own URL and a session posted to the wrong one is a 404 — never
# a silent run on the other scope's rules.


@router.post("/workflow/sessions/{session_id}/chat")
async def chat_workflow(
    session_id: str,
    request: Request,
    current_user: CurrentUser,
    service: ConversationService = Depends(_service),
) -> StreamingResponse:
    """Streams one turn of a WORKFLOW conversation."""
    return await _chat(session_id, request, current_user, service, scope="workflow")


@router.post("/app/sessions/{session_id}/chat")
async def chat_app(
    session_id: str,
    request: Request,
    current_user: CurrentUser,
    service: ConversationService = Depends(_service),
) -> StreamingResponse:
    """Streams one turn of an APP conversation."""
    return await _chat(session_id, request, current_user, service, scope="app")


async def _chat(
    session_id: str,
    request: Request,
    current_user: CurrentUser,
    service: ConversationService,
    *,
    scope: str,
) -> StreamingResponse:
    """All turn logic lives in `ChatRuntime.handle_chat`; this only decodes the
    request and encodes the response."""
    settings = get_settings()
    body = await _read_capped_body(request, settings.conversation_max_request_bytes)
    run_input: RunAgentInput = AGUIAdapter.build_run_input(body)
    text = _latest_user_text(run_input)
    if len(text) > settings.conversation_max_message_chars:
        limit = settings.conversation_max_message_chars
        raise MessageTooLargeError(f"That message is too long. Keep it under {limit:,} characters.")
    runtime = ChatRuntime(service, service.intent_agent, service.orchestrator)

    # The claim runs before any streaming, so a busy session raises here (409)
    # rather than opening a stream that immediately errors.
    events = runtime.handle_chat(session_id, current_user, text, run_input, scope=scope)
    first = await anext(events)

    async def stream():
        # aclosing: on client disconnect this generator is closed mid-stream, and
        # `events` must be closed with it so ChatRuntime's release `finally` runs
        # now rather than whenever GC gets around to finalizing it.
        async with aclosing(events):
            yield first
            async for event in events:
                yield event

    # Events are already AG-UI (ChatRuntime owns the transform + boundary); this
    # instance only encodes, which is where the Accept header applies.
    event_stream = AGUIEventStream(run_input=run_input, accept=request.headers.get("accept"))
    return event_stream.streaming_response(stream())
