"""Browser takeover and human-interaction contracts."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BrowserGateRequest(BaseModel):
    """A browser checkpoint that requires waiting for a human or external input."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    run_id: str = Field(alias="runId")
    gate_id: str = Field(alias="gateId")
    interaction_key: str = Field(alias="interactionKey")
    gate_kind: str = Field(alias="gateKind")
    timeout_seconds: float = Field(alias="timeoutSeconds", gt=0)
    checkpoint: str | None = None
    resume_entry: str | None = Field(default=None, alias="resumeEntry")
    context_json: dict[str, Any] = Field(default_factory=dict, alias="contextJson")


class BrowserTakeoverGrant(BaseModel):
    """Authorize interactive control of a live browser for a bounded period."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    run_id: str = Field(alias="runId")
    gate_id: str = Field(alias="gateId")
    interaction_id: str | None = Field(default=None, alias="interactionId")
    ttl_seconds: int = Field(default=300, alias="ttlSeconds", ge=1)
    mode: str = "interactive"
    idempotency_key: str | None = Field(default=None, alias="idempotencyKey")


__all__ = ["BrowserGateRequest", "BrowserTakeoverGrant"]
