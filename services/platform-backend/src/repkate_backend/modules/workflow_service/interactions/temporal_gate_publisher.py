"""Gate-answer delivery to the Temporal execution engine. The engine parks a human step in ``awaitGate`` and resumes when its"""


from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from repkate_backend.core.logging import get_logger

if TYPE_CHECKING:
    from temporalio.client import Client

log = get_logger(__name__)

#: Must match RunWorkflow's @SignalMethod name on the Java side.
GATE_SIGNAL = "gateAnswered"


class GateWorkflowNotFoundError(RuntimeError):
    """No running workflow for this run — the answer has nowhere to go."""


class TemporalGateAnswerPublisher:
    def __init__(
        self,
        *,
        target: str,
        namespace: str,
        workflow_id_for: Any,
        client: Client | None = None,
    ) -> None:
        self._target = target
        self._namespace = namespace
        #: run_id -> temporal workflow id. Injected because the id scheme is the
        #: executor's business, not this publisher's.
        self._workflow_id_for = workflow_id_for
        self._client = client
        self._lock = asyncio.Lock()

    async def _get_client(self) -> Client:
        async with self._lock:
            if self._client is None:
                from temporalio.client import Client as TemporalClient

                self._client = await TemporalClient.connect(
                    self._target, namespace=self._namespace
                )
            return self._client

    async def publish_gate_answer(
        self, *, run_id: str, gate_id: str, value: dict[str, Any], interaction_id: str
    ) -> None:
        workflow_id = await self._workflow_id_for(run_id)
        if workflow_id is None:
            raise GateWorkflowNotFoundError(f"no execution workflow for run {run_id}")

        client = await self._get_client()
        handle = client.get_workflow_handle(workflow_id)
        # gate_id is the op id the engine keyed its wait on; the payload shape is
        # the engine's GateAnswer record.
        await handle.signal(GATE_SIGNAL, {"opId": gate_id, "answer": value})

        log.info(
            "gate_answer_signalled",
            run_id=run_id,
            gate_id=gate_id,
            workflow_id=workflow_id,
            interaction_id=interaction_id,
        )
