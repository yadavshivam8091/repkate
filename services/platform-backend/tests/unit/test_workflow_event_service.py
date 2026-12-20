"""Workflow event service tests — the domain-event plane, no DB.

In-memory fakes exercise: publish (append row → best-effort live fanout),
live-failure isolation, replay filtering (live-only HITL questions), transport
pub/sub fan-out + cross-subscriber delivery, gateway routing (workflow + run
topics), SSE framing (hello frame / event frames), and opaque topic identity.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.events.constants import (
    RunEventType,
    is_replayable,
)
from repkate_backend.modules.workflow_service.events.gateway import (
    WorkflowLiveStreamGateway,
)
from repkate_backend.modules.workflow_service.events.identity import (
    WorkflowStreamTopics,
)
from repkate_backend.modules.workflow_service.events.protocol import (
    AGUIWorkflowEventAdapter,
    WorkflowDomainEvent,
)
from repkate_backend.modules.workflow_service.events.service import (
    WorkflowEventService,
)
from repkate_backend.modules.workflow_service.events.transport import (
    InProcessEventTransport,
    SSEFormatter,
    topic_subscription,
)


# --------------------------------------------------------------------------- #
# fakes
# --------------------------------------------------------------------------- #
class FakeEventRepo:
    """In-memory stand-in for WorkflowEventRepository (per-scope sequences)."""

    def __init__(self) -> None:
        self.appended: list[WorkflowDomainEvent] = []
        self.purged_runs: list[str] = []
        self._keys: set[str] = set()

    async def append(self, event: WorkflowDomainEvent) -> WorkflowDomainEvent:
        scope = event.run_id or event.workflow_id
        sequence = sum(
            1 for e in self.appended if (e.run_id or e.workflow_id) == scope
        ) + 1
        event = event.model_copy(update={"sequence": sequence})
        self.appended.append(event)
        return event

    async def ingest_runtime_event(
        self, event: WorkflowDomainEvent, *, event_key: str
    ) -> tuple[WorkflowDomainEvent, bool]:
        """Dedupe by event_key: first time stores + returns created=True; a
        redelivery returns the (already-stored) event + created=False."""
        if event_key in self._keys:
            return event, False
        self._keys.add(event_key)
        return await self.append(event), True

    async def delete_for_run(self, run_id: str) -> int:
        before = len(self.appended)
        self.appended = [e for e in self.appended if e.run_id != run_id]
        self.purged_runs.append(run_id)
        return before - len(self.appended)


class RecordingLive:
    def __init__(self) -> None:
        self.events: list[WorkflowDomainEvent] = []

    async def publish(self, event: WorkflowDomainEvent) -> None:
        self.events.append(event)


class ExplodingLive:
    async def publish(self, event: WorkflowDomainEvent) -> None:
        raise RuntimeError("boom")


class RecordingFinalizer:
    """Stands in for the execution service's RunFinalizerPort."""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self._fail = fail

    async def finalize_run_report(
        self,
        *,
        run_id: str,
        status: str,
        outputs: dict[str, Any],
        failed_op: dict[str, Any] | None,
    ) -> None:
        if self._fail:
            raise RuntimeError("finalize boom")
        self.calls.append(
            {"run_id": run_id, "status": status, "outputs": outputs, "failed_op": failed_op}
        )


def _event(**overrides: Any) -> WorkflowDomainEvent:
    defaults: dict[str, Any] = {
        "account_id": "acc_1",
        "workflow_id": "wf_1",
        "workflow_version_id": "wfv_1",
        "run_id": "run_1",
        "event_type": RunEventType.run_started.value,
    }
    defaults.update(overrides)
    return WorkflowDomainEvent(**defaults)


def _service(
    repo: FakeEventRepo | None = None, live: Any | None = None
) -> WorkflowEventService:
    return WorkflowEventService(
        events=repo or FakeEventRepo(),  # type: ignore[arg-type]
        live=live or RecordingLive(),
    )


# --------------------------------------------------------------------------- #
# publish (append → sequence → best-effort live fanout; no outbox by design)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_publish_appends_then_fans_out_with_assigned_sequence() -> None:
    repo = FakeEventRepo()
    live = RecordingLive()
    service = _service(repo, live)

    first = await service.publish(_event())
    second = await service.publish(_event(event_type="run.step.started"))

    # Per-run sequence assigned at append time; the live sink sees the sequenced event.
    assert (first.sequence, second.sequence) == (1, 2)
    assert [e.sequence for e in live.events] == [1, 2]
    assert len(repo.appended) == 2


@pytest.mark.asyncio
async def test_publish_scopes_sequences_per_run() -> None:
    service = _service(repo := FakeEventRepo())

    await service.publish(_event(run_id="run_a"))
    await service.publish(_event(run_id="run_b"))
    await service.publish(_event(run_id="run_a", event_type="run.completed"))

    by_run = {(e.run_id, e.sequence) for e in repo.appended}
    assert by_run == {("run_a", 1), ("run_b", 1), ("run_a", 2)}


@pytest.mark.asyncio
async def test_publish_live_failure_does_not_lose_the_row() -> None:
    """Live delivery is best-effort; the persisted row is the catch-up truth."""
    repo = FakeEventRepo()

    event = await _service(repo, ExplodingLive()).publish(_event())

    assert event.sequence == 1
    assert len(repo.appended) == 1  # row persisted despite the live sink exploding


@pytest.mark.asyncio
async def test_purge_run_events_delegates_run_scoped_deletion() -> None:
    repo = FakeEventRepo()
    service = _service(repo)
    await service.publish(_event(run_id="run_a"))
    await service.publish(_event(run_id="run_b"))

    deleted = await service.purge_run_events("run_a")

    assert deleted == 1
    assert repo.purged_runs == ["run_a"]
    assert all(e.run_id != "run_a" for e in repo.appended)


# --------------------------------------------------------------------------- #
# runtime-event ingest → run finalize (the second, durable result-delivery path)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_run_completed_event_finalizes_run_and_strips_output_values() -> None:
    """A durable RUN_COMPLETED event finalizes the run through the registered
    finalizer with the FULL output values — and those values are stripped from the
    event that gets persisted + fanned to the FE (only the light `outputs` names
    remain)."""
    repo, live = FakeEventRepo(), RecordingLive()
    service = _service(repo, live)
    finalizer = RecordingFinalizer()
    service.set_run_finalizer(finalizer)

    stored = await service.ingest_runtime_event(
        _event(
            event_type="run.completed",
            payload={
                "outputs": ["gstr1_ack"],
                "output_values": {"gstr1_ack": {"ref": "ACK123"}},
            },
        ),
        event_key="run_1:cmp",
    )

    # Finalizer got the full values.
    assert finalizer.calls == [
        {
            "run_id": "run_1",
            "status": "completed",
            "outputs": {"gstr1_ack": {"ref": "ACK123"}},
            "failed_op": None,
        }
    ]
    # Heavy key stripped from the stored + streamed event; light names kept.
    assert "output_values" not in stored.payload
    assert stored.payload["outputs"] == ["gstr1_ack"]
    assert "output_values" not in repo.appended[0].payload
    assert "output_values" not in live.events[0].payload


@pytest.mark.asyncio
async def test_run_failed_event_finalizes_with_failed_op() -> None:
    repo = FakeEventRepo()
    service = _service(repo)
    finalizer = RecordingFinalizer()
    service.set_run_finalizer(finalizer)
    failed_op = {"op_id": "op_3", "verb": "browser.execute", "error": "portal down"}

    await service.ingest_runtime_event(
        _event(event_type="run.failed", payload=failed_op),
        event_key="run_1:fail",
    )

    assert finalizer.calls[0]["status"] == "failed"
    assert finalizer.calls[0]["outputs"] == {}
    assert finalizer.calls[0]["failed_op"] == failed_op


@pytest.mark.asyncio
async def test_non_terminal_event_does_not_finalize() -> None:
    service = _service()
    finalizer = RecordingFinalizer()
    service.set_run_finalizer(finalizer)

    await service.ingest_runtime_event(
        _event(event_type="run.started"), event_key="run_1:started"
    )

    assert finalizer.calls == []


@pytest.mark.asyncio
async def test_redelivered_terminal_event_finalizes_only_once() -> None:
    """Dedupe by event_key: a redelivered RUN_COMPLETED is not re-finalized (the
    idempotent sink would skip anyway, but we don't even call it twice)."""
    service = _service()
    finalizer = RecordingFinalizer()
    service.set_run_finalizer(finalizer)
    event = _event(event_type="run.completed", payload={"output_values": {"x": 1}})

    await service.ingest_runtime_event(event, event_key="run_1:cmp")
    await service.ingest_runtime_event(event, event_key="run_1:cmp")  # redelivery

    assert len(finalizer.calls) == 1


@pytest.mark.asyncio
async def test_finalize_failure_is_swallowed_event_still_stored() -> None:
    """A finalizer error must not fail ingest — the event is still stored + fanned
    (the HTTP result path is the other safety net)."""
    repo, live = FakeEventRepo(), RecordingLive()
    service = _service(repo, live)
    service.set_run_finalizer(RecordingFinalizer(fail=True))

    stored = await service.ingest_runtime_event(
        _event(event_type="run.completed", payload={"output_values": {"x": 1}}),
        event_key="run_1:cmp",
    )

    assert stored.sequence == 1
    assert len(repo.appended) == 1  # stored despite finalize blowing up
    assert len(live.events) == 1  # and fanned out


@pytest.mark.asyncio
async def test_terminal_event_without_finalizer_registered_is_a_noop() -> None:
    """No finalizer wired (e.g. execution module absent) → ingest still stores +
    fans out, just doesn't finalize."""
    repo = FakeEventRepo()
    service = _service(repo)  # no set_run_finalizer

    stored = await service.ingest_runtime_event(
        _event(event_type="run.completed", payload={"output_values": {"x": 1}}),
        event_key="run_1:cmp",
    )

    assert stored.sequence == 1
    assert len(repo.appended) == 1


# --------------------------------------------------------------------------- #
# transport (pub/sub fan-out; the in-process stand-in for Valkey)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_transport_fans_out_to_all_topic_subscribers() -> None:
    transport = InProcessEventTransport()
    q1 = await transport.subscribe("topic-a")
    q2 = await transport.subscribe("topic-a")
    other = await transport.subscribe("topic-b")

    await transport.publish("topic-a", {"n": 1})

    assert q1.get_nowait() == {"n": 1}
    assert q2.get_nowait() == {"n": 1}
    assert other.empty()  # a different topic never receives it
    assert await transport.active_count("topic-a") == 2


@pytest.mark.asyncio
async def test_transport_unsubscribe_stops_delivery() -> None:
    transport = InProcessEventTransport()
    queue = await transport.subscribe("t")
    await transport.unsubscribe("t", queue)

    await transport.publish("t", {"n": 1})

    assert queue.empty()
    assert await transport.active_count("t") == 0


@pytest.mark.asyncio
async def test_topic_subscription_scope_always_unsubscribes() -> None:
    """The yield-scope (get_session analog) releases the subscription on exit,
    even when the body raises."""
    transport = InProcessEventTransport()

    async with topic_subscription(transport, "t") as queue:
        assert await transport.active_count("t") == 1
        assert isinstance(queue, asyncio.Queue)
    assert await transport.active_count("t") == 0  # clean exit

    with contextlib.suppress(RuntimeError):
        async with topic_subscription(transport, "t"):
            assert await transport.active_count("t") == 1
            raise RuntimeError("stream body blew up")
    assert await transport.active_count("t") == 0  # still released on error


@pytest.mark.asyncio
async def test_aclose_ends_open_streams_and_drops_subscribers() -> None:
    transport = InProcessEventTransport()
    queue = await transport.subscribe("t")

    await transport.aclose()

    assert queue.get_nowait() is None  # sentinel ends the subscriber's stream
    assert await transport.active_count("t") == 0


# --------------------------------------------------------------------------- #
# replay filter (HITL questions are live-only)
# --------------------------------------------------------------------------- #
def test_hitl_questions_are_live_only_answers_replayable() -> None:
    assert not is_replayable("hitl.asked")  # never re-served from the DB
    assert is_replayable("hitl.answered")  # answers are history
    assert is_replayable(RunEventType.run_step_finished.value)


# --------------------------------------------------------------------------- #
# identity
# --------------------------------------------------------------------------- #
def test_opaque_topics_are_stable_signed_and_kind_prefixed() -> None:
    topics = WorkflowStreamTopics("secret-a")

    workflow_topic = topics.workflow("wf_1")
    assert workflow_topic == topics.workflow("wf_1")  # deterministic
    assert workflow_topic.startswith("stream:wf:")
    assert "wf_1" not in workflow_topic  # opaque — raw id never leaks
    assert topics.run("run_1").startswith("stream:rn:")
    # A different secret yields different topics (unforgeable without the secret).
    assert WorkflowStreamTopics("secret-b").workflow("wf_1") != workflow_topic


# --------------------------------------------------------------------------- #
# gateway + transport (publish routing + SSE)
# --------------------------------------------------------------------------- #
def _gateway(
    transport: InProcessEventTransport, topics: WorkflowStreamTopics
) -> WorkflowLiveStreamGateway:
    return WorkflowLiveStreamGateway(
        transport=transport,
        topics=topics,
        adapter=AGUIWorkflowEventAdapter(),
        heartbeat_seconds=1,
    )


@pytest.mark.asyncio
async def test_gateway_routes_run_events_to_workflow_and_run_topics() -> None:
    transport = InProcessEventTransport()
    topics = WorkflowStreamTopics("secret")
    gateway = _gateway(transport, topics)
    event = _event()

    received: list[dict[str, Any]] = []

    async def subscriber(response_iter: Any) -> None:
        async for chunk in response_iter:
            if chunk.startswith("data: "):
                envelope = json.loads(chunk[len("data: ") :])
                if envelope["name"] == "workflow.event":
                    received.append(envelope)
                    return

    wf_resp = gateway.workflow_stream_response(workflow_id="wf_1").body_iterator
    run_resp = gateway.run_stream_response(run_id="run_1").body_iterator
    tasks = [
        asyncio.create_task(subscriber(wf_resp)),
        asyncio.create_task(subscriber(run_resp)),
    ]
    await asyncio.sleep(0)  # let subscribers attach
    await gateway.publish(event)
    await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)

    assert len(received) == 2
    for envelope in received:
        assert envelope["type"] == "CUSTOM"
        assert envelope["value"]["event_id"] == event.event_id


@pytest.mark.asyncio
async def test_workflow_scoped_event_skips_run_topic() -> None:
    transport = InProcessEventTransport()
    topics = WorkflowStreamTopics("secret")
    gateway = _gateway(transport, topics)

    await gateway.publish(
        _event(run_id=None, event_type="step.added")
    )  # no subscribers — must not raise; run topic untouched

    assert await transport.active_count(topics.run("run_1")) == 0


@pytest.mark.asyncio
async def test_stream_yields_hello_frame_then_events() -> None:
    transport = InProcessEventTransport()
    topics = WorkflowStreamTopics("secret")
    gateway = _gateway(transport, topics)
    chunks: list[str] = []

    async def consume() -> None:
        async for chunk in gateway.run_stream_response(run_id="run_1").body_iterator:
            chunks.append(chunk)
            if len(chunks) == 2:
                return

    task = asyncio.create_task(consume())
    await asyncio.sleep(0)
    await gateway.publish(_event(event_type="run.started"))
    await asyncio.wait_for(task, timeout=2)

    hello = json.loads(chunks[0][len("data: ") :])
    assert hello["name"] == "workflow.connection"
    assert hello["value"]["active_subscribers"] == 1
    assert json.loads(chunks[1][len("data: ") :])["name"] == "workflow.event"


def test_sse_formatter_frames() -> None:
    assert SSEFormatter.event({"a": 1}) == 'data: {"a": 1}\n\n'
    assert SSEFormatter.keepalive() == ": keepalive\n\n"
