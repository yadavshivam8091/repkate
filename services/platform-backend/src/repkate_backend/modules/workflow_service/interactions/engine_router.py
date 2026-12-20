"""Engine-facing HITL route: raise a gate for a parked run. The execution engine calls this from ``awaitGate`` before it parks, then waits"""


from __future__ import annotations

from typing import Annotated, Any, Protocol, cast

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .user_interaction_router import require_runtime_access

engine_router = APIRouter(prefix="/internal", tags=["execution-engine"])


class InteractionRequestIn(BaseModel):
    """What the engine's ``InteractionRequest`` record serialises to."""

    model_config = ConfigDict(extra="ignore")

    runId: str = Field(min_length=1, max_length=80)  # noqa: N815 — Java record field
    opId: str = Field(min_length=1, max_length=200)  # noqa: N815
    prompt: dict[str, Any] = Field(default_factory=dict)


class RunLookupPort(Protocol):
    async def get(self, run_id: str) -> Any | None: ...


class InteractionCreatePort(Protocol):
    async def create_runtime_interaction(
        self, account_id: str, run_id: str, req: Any
    ) -> Any: ...


def _runs(request: Request) -> RunLookupPort:
    return cast(RunLookupPort, request.app.state._engine_run_lookup)


def _interactions(request: Request) -> InteractionCreatePort:
    return cast(InteractionCreatePort, request.app.state._user_interaction_service)


@engine_router.post("/interactions", dependencies=[Depends(require_runtime_access)])
async def create_interaction(
    body: InteractionRequestIn,
    runs: Annotated[RunLookupPort, Depends(_runs)],
    interactions: Annotated[InteractionCreatePort, Depends(_interactions)],
) -> dict[str, str]:
    """Raise a pending interaction for a run parked at a human step.

    The engine sends only run + op, so the account and workflow are resolved
    from the run row here. Idempotent: the engine may retry this activity, and
    ``interaction_key`` makes a repeat return the existing interaction rather
    than raising a second gate for the same op.
    """
    from .user_interaction_schemas import RuntimeInteractionCreate

    run = await runs.get(body.runId)
    if run is None:
        raise HTTPException(status_code=404, detail="Unknown run")

    prompt = dict(body.prompt)
    created = await interactions.create_runtime_interaction(
        run.account_id,
        body.runId,
        RuntimeInteractionCreate(
            interaction_key=f"gate:{body.runId}:{body.opId}",
            run_id=body.runId,
            workflow_id=run.workflow_id,
            workflow_version_id=run.workflow_version_id or "",
            op_id=body.opId,
            step_id=body.opId,
            # The engine does not distinguish approval from input — the payload
            # does. Default to a plain input gate when it says nothing.
            kind=str(prompt.get("kind") or "runtime_user_input"),
            # `prompt` is the human-readable ask; the rest of the engine's
            # payload is structured context the UI renders the form from.
            prompt=str(prompt.get("title") or prompt.get("prompt") or "")[:4000] or None,
            context_json=prompt,
        ),
    )
    return {"interaction_id": getattr(created, "id", "")}
