"""Account-scoped notification delivery API routes and dependency wiring."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from repkate_backend.modules.user_service.dependencies import CurrentUser

from .models import (
    API_PREFIX,
    API_TAG,
    NotificationChannel,
    NotificationDeliveryStatus,
    NotificationProviderError,
)
from .schemas import (
    NotificationCallbackOut,
    NotificationDeliveryCreate,
    NotificationDeliveryOut,
)
from .service import NotificationService


def get_notification_service(request: Request) -> NotificationService:
    return cast(NotificationService, request.app.state._notification_service)


NotificationServiceDep = Annotated[
    NotificationService,
    Depends(get_notification_service),
]


router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


@router.post("", status_code=201, response_model=NotificationDeliveryOut)
async def create_notification(
    body: NotificationDeliveryCreate,
    current_user: CurrentUser,
    service: NotificationServiceDep,
) -> NotificationDeliveryOut:
    return await service.create_delivery(current_user.account_id, body)


@router.get("", response_model=list[NotificationDeliveryOut])
async def list_notifications(
    current_user: CurrentUser,
    service: NotificationServiceDep,
    channel: NotificationChannel | None = None,
    status: NotificationDeliveryStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[NotificationDeliveryOut]:
    return await service.list_deliveries(
        current_user.account_id,
        channel=channel,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.get("/callbacks/whatsapp", include_in_schema=False)
async def verify_whatsapp_callback(
    request: Request,
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> int:
    settings = request.app.state.settings
    if (
        mode != "subscribe"
        or not settings.whatsapp_verify_token
        or verify_token != settings.whatsapp_verify_token
        or challenge is None
    ):
        raise HTTPException(status_code=403, detail="Webhook verification failed")
    try:
        return int(challenge)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook challenge") from exc


@router.post("/callbacks/whatsapp", response_model=NotificationCallbackOut)
async def receive_whatsapp_callback(
    request: Request,
    service: NotificationServiceDep,
    signature: Annotated[str, Header(alias="X-Hub-Signature-256")],
) -> NotificationCallbackOut:
    try:
        return await service.process_whatsapp_callback(
            await request.body(),
            signature,
            request.app.state.settings.whatsapp_app_secret,
        )
    except NotificationProviderError as exc:
        raise HTTPException(status_code=401, detail=exc.safe_message) from exc


@router.post("/callbacks/twilio", response_model=NotificationCallbackOut)
async def receive_twilio_callback(
    request: Request,
    service: NotificationServiceDep,
    signature: Annotated[str, Header(alias="X-Twilio-Signature")],
) -> NotificationCallbackOut:
    settings = request.app.state.settings
    form_data = await request.form()
    form = {str(key): str(value) for key, value in form_data.items()}
    callback_url = settings.twilio_callback_base_url or str(request.url)
    try:
        return await service.process_twilio_callback(
            callback_url=callback_url,
            form=form,
            signature=signature,
            auth_token=settings.twilio_auth_token,
        )
    except NotificationProviderError as exc:
        raise HTTPException(status_code=401, detail=exc.safe_message) from exc


@router.get("/{notification_id}", response_model=NotificationDeliveryOut)
async def get_notification(
    notification_id: str,
    current_user: CurrentUser,
    service: NotificationServiceDep,
) -> NotificationDeliveryOut:
    return await service.get_delivery(current_user.account_id, notification_id)
