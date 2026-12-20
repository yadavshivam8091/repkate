"""Low-cardinality Prometheus HTTP metrics."""

from __future__ import annotations

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.responses import Response

HTTP_REQUESTS = Counter(
    "repkate_http_requests_total",
    "HTTP requests handled by the platform backend.",
    ("method", "route", "status"),
)
HTTP_DURATION = Histogram(
    "repkate_http_request_duration_seconds",
    "Platform backend HTTP request latency.",
    ("method", "route"),
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

# Conversation labels intentionally exclude account, user, session, workflow, and
# interaction identifiers. Those belong in structured logs/traces, never Prometheus.
CONVERSATION_TURNS = Counter(
    "repkate_conversation_turns_total",
    "Conversation turns accepted by the backend.",
    ("kind", "outcome"),
)
CONVERSATION_TURN_DURATION = Histogram(
    "repkate_conversation_turn_duration_seconds",
    "Conversation turn handling duration before asynchronous generation continues.",
    ("kind", "outcome"),
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
CONVERSATION_INTERACTIONS = Counter(
    "repkate_conversation_interactions_total",
    "Chat interaction card submissions by outcome.",
    ("outcome",),
)
def metrics_response() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
