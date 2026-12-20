"""The HTTP front door for a SINGLE agent step.

`POST /v1/execute` is the connector-service contract, so the Java engine's one
`ExecutorPort` reaches this service and the connector service the same way. It starts
the same `AgentRunWorkflow` and waits: there is one loop in this repo, and a step is
just a run nobody made a plan for.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from temporalio.client import Client
from temporalio.service import RPCError

from . import config, registry, validate
from .contract import ExecuteRequest, ExecuteResponse

_client: Client | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _client
    _client = await Client.connect(config.TEMPORAL_ADDRESS, namespace=config.TEMPORAL_NAMESPACE)
    yield


app = FastAPI(title="repkate-ai-agents", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "agents": len(registry.all())}


@app.get("/v1/catalog")
async def catalog() -> dict:
    return {"capabilities": registry.catalog()}


@app.post("/v1/execute", response_model=ExecuteResponse)
async def execute(request: ExecuteRequest) -> ExecuteResponse:
    definition = registry.get(request.capability)
    if definition is None:
        raise HTTPException(404, detail={"kind": "permanent", "message": "no such agent"})
    try:
        validate.check(definition.input_schema, request.input, "input")
    except validate.SchemaError as error:
        raise HTTPException(400, detail={"kind": "permanent", "message": str(error)})

    assert _client is not None
    try:
        output = await _client.execute_workflow(
            "AgentRunWorkflow",
            {
                # Idempotency is Temporal's, not ours: a repeated delivery reuses the
                # workflow id and is rejected before any model call happens.
                "run_id": request.idempotency or f"step_{uuid.uuid4().hex}",
                "account_id": request.account_id,
                "inputs": request.input,
                "definition": definition.model_dump(),
            },
            id=f"agent:{request.capability}:{request.idempotency or uuid.uuid4().hex}",
            task_queue=config.TASK_QUEUE,
        )
    except RPCError as error:
        raise HTTPException(503, detail={"kind": "transient", "message": str(error)})
    return ExecuteResponse(output=output)
