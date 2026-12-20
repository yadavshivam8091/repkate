"""The live stream gateway — publishes envelopes to the transport, serves SSE. ``publish`` routes each domain event onto its workflow topic and (when"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from starlette.responses import StreamingResponse

from .identity import WorkflowStreamTopics
from .protocol import AGUIWorkflowEventAdapter, WorkflowDomainEvent
from .transport import EventTransportPort, SSEFormatter, topic_subscription

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}


class WorkflowLiveStreamGateway:
    def __init__(
        self,
        *,
        transport: EventTransportPort,
        topics: WorkflowStreamTopics,
        adapter: AGUIWorkflowEventAdapter,
        heartbeat_seconds: int = 15,
    ) -> None:
        self._transport = transport
        self._topics = topics
        self._adapter = adapter
        self._heartbeat = heartbeat_seconds

    async def publish(self, event: WorkflowDomainEvent) -> None:
        """Fan one domain event out to its workflow + run topics (live only)."""
        envelope = self._adapter.workflow_event(event)
        await self._transport.publish(self._topics.workflow(event.workflow_id), envelope)
        if event.run_id:
            await self._transport.publish(self._topics.run(event.run_id), envelope)

    def workflow_stream_response(self, *, workflow_id: str) -> StreamingResponse:
        return self._stream_response(topic=self._topics.workflow(workflow_id))

    def run_stream_response(self, *, run_id: str) -> StreamingResponse:
        return self._stream_response(topic=self._topics.run(run_id))

    def _stream_response(self, *, topic: str) -> StreamingResponse:
        return StreamingResponse(
            self._sse(topic),
            media_type="text/event-stream",
            headers=_SSE_HEADERS,
        )

    async def _sse(self, topic: str) -> AsyncIterator[str]:
        """One subscriber's SSE frames: hello, then events, with keepalives.

        The subscription scope (``topic_subscription``) guarantees the transport
        connection is released when the browser disconnects — same yield-and-clean
        shape as ``db.session.get_session``."""
        async with topic_subscription(self._transport, topic) as queue:
            count = await self._transport.active_count(topic)
            hello = self._adapter.connection_event(stream_id=topic, active_subscribers=count)
            yield SSEFormatter.event(hello)
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=self._heartbeat)
                except TimeoutError:
                    yield SSEFormatter.keepalive()
                    continue
                if item is None:
                    return
                yield SSEFormatter.event(item)
