"""Everything the loop needs from the outside world. Three calls, not three subsystems.

This is where Pydantic AI is allowed to exist. An activity is retried and replayed by
re-running it, not by replaying its effects, so nondeterminism here costs nothing.
"""

from __future__ import annotations

from typing import Any

import httpx
from temporalio import activity
from temporalio.exceptions import ApplicationError

from . import compile, config, quota, validate
from .contract import CapabilityCall


@activity.defn(name="agent_turn")
async def agent_turn(payload: dict[str, Any]) -> dict[str, Any]:
    """One model call. The only place in the platform an LLM key is used."""
    async with quota.slot(payload.get("account_id")):
        try:
            return await compile.turn(
                payload["definition"],
                payload["granted"],
                payload.get("history"),
                payload.get("results"),
                payload.get("inputs"),
            )
        except validate.SchemaError as error:
            # The model retried against the schema and still could not produce it.
            # That is the agent's answer being wrong, not the call failing.
            raise ApplicationError(str(error), type=quota.OUTPUT_INVALID, non_retryable=True)
        except ValueError as error:
            # A model outside the allowlist. Retrying cannot put it back on.
            raise ApplicationError(str(error), type="agent.model_not_allowed", non_retryable=True)


@activity.defn(name="execute_capability")
async def execute_capability(call: dict[str, Any]) -> Any:
    """Run one granted capability, somewhere else.

    The body is `ExecutorPort.ExecuteRequest` exactly — the same contract the Java
    engine posts, so the connector service sees one caller shape and not two.
    """
    request = CapabilityCall.model_validate(call)
    async with _client(config.CONNECTOR_SERVICE_URL) as client:
        response = await client.post("/v1/execute", json=request.model_dump())
        _raise_for(response, request.capability)
        body = response.json()
    # Executors reply with an {status, output} envelope; the model gets the output.
    return body.get("output", body) if isinstance(body, dict) else body


@activity.defn(name="create_interaction")
async def create_interaction(payload: dict[str, Any]) -> None:
    """Record the question a human has to answer, so an approval shows up in the UI.

    Same endpoint and same body as the Java engine's human gate. The answer comes
    back as an `approved` signal on this workflow, not as this call's return — which
    is why holding a human up costs no worker.
    """
    async with _client(config.BACKEND_URL) as client:
        response = await client.post("/internal/interactions", json=payload)
        _raise_for(response, "create_interaction")


def _client(base_url: str) -> httpx.AsyncClient:
    headers = {"Authorization": f"Bearer {config.SERVICE_TOKEN}"} if config.SERVICE_TOKEN else {}
    return httpx.AsyncClient(base_url=base_url, headers=headers, timeout=120.0)


def _raise_for(response: httpx.Response, what: str) -> None:
    if response.status_code < 300:
        return
    # Prefer the executor's own classification: it knows a 429 means wait and a 403
    # means stop. The status is only a fallback.
    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    kind = body.get("kind") or ("transient" if response.status_code >= 500 else "permanent")
    raise ApplicationError(
        body.get("message") or f"{what} failed with {response.status_code}",
        type=f"capability.{kind}",
        non_retryable=kind == "permanent",
    )


ALL = [agent_turn, execute_capability, create_interaction]
