"""The wire. Everything that crosses a process boundary is described exactly once here.

Not imported by `workflow.py` — the workflow speaks plain dicts so that nothing but
stdlib is ever resolved inside the Temporal sandbox.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

# ── inbound: the connector-service contract, which this service also speaks ──


class ExecuteRequest(BaseModel):
    """`POST /v1/execute`. Identical to the connector service's, so the Java engine's
    one `ExecutorPort` serves both and differs only by base URL."""

    capability: str
    capability_version: str = "1"
    account_id: str | None = None
    connection_id: str | None = None
    input: dict[str, Any] = Field(default_factory=dict)
    idempotency: str | None = None


class ExecuteResponse(BaseModel):
    status: str = "completed"
    output: dict[str, Any]


# ── outbound: one granted capability, run somewhere else ─────────────────────


class CapabilityCall(BaseModel):
    """The exact body `ExecutorPort.ExecuteRequest` deserialises on the Java side, and
    the same one the connector service accepts. Field names are the contract."""

    capability: str
    capability_version: str = "1"
    connection_id: str | None = None
    input: dict[str, Any] = Field(default_factory=dict)


# ── the definition: what an agent IS ─────────────────────────────────────────


class Granted(BaseModel):
    """One capability this agent may call. `input_schema` becomes the tool's
    parameters; the runner never sees the implementation."""

    capability_ref: str
    capability_version: str = "1"
    description: str | None = None
    input_schema: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    #: Resolved by the backend at publish. The runner forwards it and cannot redeem it.
    connection_id: str | None = None


class Limits(BaseModel):
    """A definition may lower any of these and never raise one — see `quota.limits`."""

    max_steps: int | None = None
    max_spend_usd: float | None = None
    deadline_sec: int | None = None


class Definition(BaseModel):
    """A prebuilt agent from `definitions/`, or a user-created one from the plan.
    There is no difference between the two at runtime — that is the whole point."""

    capability_ref: str
    display_name: str | None = None
    description: str | None = None
    model: str | None = None
    instructions: str
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    capabilities: list[Granted] = Field(default_factory=list)
    limits: Limits | None = None


# ── the loop's own payloads ──────────────────────────────────────────────────


class AgentRunCommand(BaseModel):
    """What `AgentRunWorkflow` is started with.

    The Java parent hands its OWN `run_id` down: a pass-through parent does not mint
    a second run row. `plan` is the raw plan.v1 the parent already fetched, forwarded
    verbatim so the agent half of the plan is read on this side only.
    """

    run_id: str
    account_id: str | None = None
    workflow_id: str | None = None
    version_id: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    plan: str | None = None
    #: Set on the `/v1/execute` path, where there is no plan to read.
    definition: Definition | None = None
