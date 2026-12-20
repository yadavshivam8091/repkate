"""Gate answers reach the parked run as a Temporal signal.

This replaced a DBOS-mailbox publisher left over from the pre-Temporal design.
Had that gone unnoticed, gates would have raised correctly and then hung
forever — the engine waits on `gateAnswered` and nothing else.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.interactions.temporal_gate_publisher import (
    GateWorkflowNotFoundError,
    TemporalGateAnswerPublisher,
)


class _Handle:
    def __init__(self) -> None:
        self.signals: list[tuple[str, Any]] = []

    async def signal(self, name: str, payload: Any) -> None:
        self.signals.append((name, payload))


class _Client:
    def __init__(self) -> None:
        self.handle = _Handle()
        self.asked_for: list[str] = []

    def get_workflow_handle(self, workflow_id: str) -> _Handle:
        self.asked_for.append(workflow_id)
        return self.handle


def _publisher(client: _Client, workflow_id: str | None = "run:wf_1:run_1"):
    async def workflow_id_for(run_id: str) -> str | None:
        return workflow_id

    return TemporalGateAnswerPublisher(
        target="unused", namespace="default", workflow_id_for=workflow_id_for, client=client
    )


@pytest.mark.asyncio
async def test_the_answer_is_signalled_to_the_runs_workflow() -> None:
    client = _Client()

    await _publisher(client).publish_gate_answer(
        run_id="run_1", gate_id="hold", value={"approved": True}, interaction_id="pa_1"
    )

    assert client.asked_for == ["run:wf_1:run_1"]
    name, payload = client.handle.signals[0]
    # Name and payload shape are the engine's @SignalMethod contract.
    assert name == "gateAnswered"
    assert payload == {"opId": "hold", "answer": {"approved": True}}


@pytest.mark.asyncio
async def test_the_op_id_is_what_the_engine_keyed_its_wait_on() -> None:
    """A gate answer routed to the wrong op leaves the run parked forever while
    reporting success to the person who answered."""
    client = _Client()

    await _publisher(client).publish_gate_answer(
        run_id="run_1", gate_id="second_gate", value={"values": {"otp": "123"}},
        interaction_id="pa_2",
    )

    assert client.handle.signals[0][1]["opId"] == "second_gate"


@pytest.mark.asyncio
async def test_no_workflow_for_the_run_is_an_error_not_a_silent_drop() -> None:
    """Swallowing this would tell the user their approval landed when the run
    can never resume."""
    client = _Client()

    with pytest.raises(GateWorkflowNotFoundError):
        await _publisher(client, workflow_id=None).publish_gate_answer(
            run_id="run_gone", gate_id="hold", value={}, interaction_id="pa_3"
        )

    assert client.handle.signals == []
