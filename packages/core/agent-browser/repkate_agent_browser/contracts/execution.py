"""Switchable browser execution contracts.

These models describe policy and normalized results only. Provider SDK objects,
live page handles, model clients, and plaintext secrets stay behind execution ports.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .evidence import ArtifactRef, EvidenceRef
from .failures import BrowserFailureClass


class BrowserExecutionMode(StrEnum):
    SCRIPTED_ONLY = "scripted_only"
    SCRIPTED_THEN_STAGEHAND = "scripted_then_stagehand"
    SCRIPTED_THEN_BROWSER_USE = "scripted_then_browser_use"
    STAGEHAND_ONLY = "stagehand_only"
    BROWSER_USE_ONLY = "browser_use_only"


class BrowserStrategy(StrEnum):
    PLAYWRIGHT = "playwright"
    STAGEHAND = "stagehand"
    BROWSER_USE = "browser_use"
    HUMAN = "human"


class AgentSideEffectPolicy(StrEnum):
    FORBID = "forbid"
    REQUIRE_CONFIRMATION = "require_confirmation"
    PREAUTHORIZED = "preauthorized"


DEFAULT_FALLBACK_FAILURES = (
    BrowserFailureClass.RECIPE_NOT_FOUND,
    BrowserFailureClass.SELECTOR_DRIFT,
    BrowserFailureClass.UNKNOWN,
)


class BrowserFallbackPolicy(BaseModel):
    """Closed policy controlling whether and how an LLM browser may run."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    mode: BrowserExecutionMode = BrowserExecutionMode.SCRIPTED_ONLY
    fallback_on: tuple[BrowserFailureClass, ...] = Field(
        default=DEFAULT_FALLBACK_FAILURES,
        alias="fallbackOn",
    )
    max_agent_steps: int = Field(default=20, ge=1, le=500, alias="maxAgentSteps")
    max_agent_duration_ms: int = Field(
        default=180_000, ge=1_000, le=3_600_000, alias="maxAgentDurationMs"
    )
    max_model_cost_usd: float = Field(default=0.25, ge=0, alias="maxModelCostUsd")
    side_effects: AgentSideEffectPolicy = Field(
        default=AgentSideEffectPolicy.REQUIRE_CONFIRMATION,
        alias="sideEffects",
    )
    allowed_origins: tuple[str, ...] = Field(alias="allowedOrigins", min_length=1)
    # ── U8 model governance: the agent's LLM sees the live page, so the model
    #    it runs on must meet the account's data-handling bar (rev 4 §16 U8) ──
    zero_retention_required: bool = Field(default=True, alias="zeroRetentionRequired")
    training_disabled_required: bool = Field(default=True, alias="trainingDisabledRequired")
    allowed_model_regions: tuple[str, ...] = Field(default=(), alias="allowedModelRegions")
    # NOTE: not enforced at the adapter layer today. The Stagehand binary and
    # browser-use each construct and send the model request themselves (page
    # content included), so our Python never sees the payload to measure it.
    # Enforcing this needs a model-proxy the agent's base_url points at (the
    # §14.5 spike) — until that exists this bound is advisory, not a guarantee.
    max_model_payload_bytes: int = Field(
        default=200_000, ge=1, le=5_000_000, alias="maxModelPayloadBytes"
    )

    def require_model(
        self,
        *,
        provider: str,
        region: str | None,
        zero_retention: bool,
        training_disabled: bool,
    ) -> None:
        """Fail closed unless the configured agent model meets this policy (U8).

        Called at the runtime where the agent model client is built. An agent
        tier must never run on a model that violates the account's retention /
        training / region requirements — page content reaches that model.
        """
        if self.zero_retention_required and not zero_retention:
            raise ValueError(f"model {provider!r} does not guarantee zero retention")
        if self.training_disabled_required and not training_disabled:
            raise ValueError(f"model {provider!r} does not disable training on inputs")
        if self.allowed_model_regions and region not in self.allowed_model_regions:
            raise ValueError(
                f"model region {region!r} not in allowed {self.allowed_model_regions}"
            )


class BrowserSessionHandle(BaseModel):
    """Provider-neutral descriptor for one live browser session.

    ``cdp_url`` is runtime-only secret material. Pydantic masks it in repr/dumps;
    it must never be persisted in workflow JSON, events, or journals.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    provider_session_id: str = Field(min_length=1)
    profile_ref: str | None = None
    cdp_url: SecretStr | None = None
    stagehand_session_id: str | None = None
    active_page_id: str | None = None
    owner: BrowserStrategy = BrowserStrategy.PLAYWRIGHT
    supported_strategies: tuple[BrowserStrategy, ...] = (BrowserStrategy.PLAYWRIGHT,)

    def require_cdp_url(self) -> str:
        if self.cdp_url is None:
            raise ValueError(f"browser provider {self.provider!r} exposes no CDP endpoint")
        return self.cdp_url.get_secret_value()

    def require_strategy(self, strategy: BrowserStrategy) -> None:
        if strategy not in self.supported_strategies:
            raise ValueError(
                f"browser provider {self.provider!r} does not support {strategy.value!r}"
            )


class AgentBrowserGoal(BaseModel):
    """Bounded, model-visible objective for an agent browser strategy."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    instruction: str = Field(min_length=1, max_length=20_000)
    start_url: str | None = Field(default=None, alias="startUrl")
    output_schema: dict[str, Any] = Field(default_factory=dict, alias="outputSchema")
    side_effecting: bool = Field(default=False, alias="sideEffecting")
    # Explicit read/act selector for the agent browser. side_effecting alone is
    # the wrong signal: a NON-side-effecting goal can still need page actions
    # (open a tab, apply a filter, click "Load invoices") before its data
    # exists. "extract" = pure DOM read; "act" = agent drives the page (and
    # post-extracts against output_schema). None → the bridge falls back to the
    # side_effecting default, so existing capabilities are unaffected.
    execution_kind: Literal["extract", "act"] | None = Field(
        default=None, alias="executionKind"
    )
    confirmation_ref: str | None = Field(default=None, alias="confirmationRef")
    # SecretStr values: never leaked to the LLM prompt (Stagehand only ever
    # sends the model a `%name%` placeholder + optional description, resolving
    # the real value locally at DOM-action time — confirmed against Stagehand
    # source, 2026-07-12 spike) — masked here too so a repr/dump/log of this
    # model can't leak them either.
    variables: dict[str, SecretStr] | None = Field(default=None, alias="variables")


class ObservedAction(BaseModel):
    """One clickable/fillable candidate found by Stagehand's ``observe`` call.

    Informational only — NOT a restriction on what ``act`` may do. ``act``
    accepts either a fresh natural-language instruction (fully open, can
    target anything on the page) or one of these objects to deterministically
    REPLAY a previously observed action (an opt-in efficiency, e.g. caching a
    known-good heal) without spending another model call. Never a closed
    candidate list the model is forced to pick from.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    description: str = Field(min_length=1)
    selector: str = Field(min_length=1)
    method: str | None = None
    arguments: tuple[str, ...] = ()


class AgentActionTrace(BaseModel):
    """Sanitized action metadata safe for bounded persistence and UI progress."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int = Field(ge=0)
    action: str = Field(min_length=1)
    url_origin: str | None = None
    status: Literal["started", "completed", "failed", "blocked"]
    detail: str = Field(default="", max_length=2_000)


class AgentUsage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    model_cost_usd: float = Field(default=0, ge=0)


class AgentBrowserResult(BaseModel):
    """Normalized result returned by Stagehand and browser-use adapters."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["completed", "needs_attention", "failed"]
    strategy: BrowserStrategy
    outputs: dict[str, Any] = Field(default_factory=dict)
    artifacts: tuple[ArtifactRef, ...] = ()
    evidence: tuple[EvidenceRef, ...] = ()
    trace: tuple[AgentActionTrace, ...] = ()
    usage: AgentUsage = Field(default_factory=AgentUsage)
    failure_class: BrowserFailureClass | None = None
    detail: str = Field(default="", max_length=4_000)


class BrowserStrategyTransition(BaseModel):
    """Stable event/journal record for execution-strategy changes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: str
    op_id: str
    sequence: int = Field(ge=0)
    from_strategy: BrowserStrategy | None = None
    to_strategy: BrowserStrategy
    reason: str = Field(min_length=1, max_length=1_000)
    ts: str = Field(min_length=1)


__all__ = [
    "AgentActionTrace",
    "AgentBrowserGoal",
    "AgentBrowserResult",
    "AgentSideEffectPolicy",
    "AgentUsage",
    "BrowserExecutionMode",
    "BrowserFallbackPolicy",
    "BrowserSessionHandle",
    "BrowserStrategy",
    "BrowserStrategyTransition",
    "DEFAULT_FALLBACK_FAILURES",
]
