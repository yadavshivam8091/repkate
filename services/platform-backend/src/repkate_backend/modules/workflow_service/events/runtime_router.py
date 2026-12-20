"""Authenticated runtime event ingress and internal heal-proposal reads."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from repkate_backend.modules.workflow_service.interactions.user_interaction_router import (
    require_runtime_access,
)

from .protocol import WorkflowDomainEvent
from .service import WorkflowEventService

runtime_router = APIRouter(prefix="/api/v1/runtime", tags=["runtime"])
admin_router = APIRouter(prefix="/api/v1/internal/runtime-events", tags=["internal-runtime-events"])


class RuntimeEventIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    event_id: str = Field(validation_alias=AliasChoices("eventId", "event_id"))
    event_key: str = Field(validation_alias=AliasChoices("eventKey", "event_key"))
    account_id: str = Field(validation_alias=AliasChoices("accountId", "account_id"))
    run_id: str = Field(validation_alias=AliasChoices("runId", "run_id"))
    workflow_id: str = Field(validation_alias=AliasChoices("workflowId", "workflow_id"))
    workflow_version_id: str | None = Field(
        default=None, validation_alias=AliasChoices("workflowVersionId", "workflow_version_id")
    )
    event_type: str = Field(validation_alias=AliasChoices("eventType", "event_type"))
    step_id: str | None = Field(default=None, validation_alias=AliasChoices("stepId", "step_id"))
    payload: dict[str, Any] = Field(default_factory=dict)


def get_service(request: Request) -> WorkflowEventService:
    return request.app.state._workflow_event_service  # type: ignore[no-any-return]


ServiceDep = Annotated[WorkflowEventService, Depends(get_service)]


@runtime_router.post("/events")
async def ingest_event(
    body: RuntimeEventIn,
    service: ServiceDep,
    _auth: Annotated[None, Depends(require_runtime_access)],
) -> dict[str, object]:
    _ = _auth
    event_type = (
        "heal.proposed"
        if body.event_type == "HEAL_PROPOSED"
        else body.event_type.lower().replace("_", ".")
    )
    event = await service.ingest_runtime_event(
        WorkflowDomainEvent(
            event_id=body.event_id,
            account_id=body.account_id,
            workflow_id=body.workflow_id,
            workflow_version_id=body.workflow_version_id,
            run_id=body.run_id,
            step_id=body.step_id,
            event_type=event_type,
            payload=body.payload,
        ),
        event_key=body.event_key,
    )
    return {"event_id": event.event_id, "sequence": event.sequence}


@admin_router.get("/heal-proposals")
async def heal_proposals(
    portal: str,
    action: str,
    service: ServiceDep,
    offset: int = 0,
    limit: int = 100,
    _auth: Annotated[None, Depends(require_runtime_access)] = None,
) -> dict[str, object]:
    _ = _auth
    rows = await service.list_heal_proposals(
        portal=portal, action=action, offset=offset, limit=limit
    )
    return {
        "items": [
            {
                "event_id": row.id,
                "run_id": row.run_id,
                "portal": row.portal,
                "action": row.action,
                "payload": row.payload_json,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    }
