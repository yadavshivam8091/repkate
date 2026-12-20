"""recipe.v1 — the browser recipe wire contract, SHARED by backend + runtime.

The backend stores/serves recipe.v1 envelopes; the runtime executes them. Both
pin the same digest, so a recipe that changed under a pinned run fails
verification before step 1. Execution-only concerns (how a page is driven) stay
in ``repkate_agent_browser``; this module is pure wire data (BROWSER_EXECUTION
rev 4 §4). ``repkate_agent_browser.contracts`` re-exports every name here.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any, Literal

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, model_validator

# ── selectors ─────────────────────────────────────────────────────────────────

SelectorStrategy = Literal["css", "role", "text", "xpath", "testid"]


class SelectorObject(BaseModel):
    """One rung of a selector ladder — never a bare string (rev 4)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    strategy: SelectorStrategy
    value: str = Field(min_length=1)
    name: str | None = None
    frame: str | None = None
    tab: int | None = Field(default=None, ge=0)
    index: int | None = Field(default=None, ge=0)
    strict: bool = True
    must_be_visible: bool = True
    timeout_ms: int = Field(default=15000, ge=0, le=600000)


# ── conditions + deterministic extraction ───────────────────────────────────────

ExtractKind = Literal["text", "attribute", "table", "regex", "read_json_script_tag"]
ConditionKind = Literal[
    "url_matches", "selector_visible", "text_present", "download_exists", "extract_evidence"
]


class ExtractOp(BaseModel):
    """A deterministic extraction. ``into`` names the Out field / evidence key."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    extract: ExtractKind
    into: str = Field(min_length=1)
    selector: SelectorObject | None = None
    attribute: str | None = None
    pattern: str | None = None
    script_id: str | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> ExtractOp:
        if self.extract == "read_json_script_tag":
            if not self.script_id:
                raise ValueError("read_json_script_tag requires script_id")
            return self
        if self.selector is None:
            raise ValueError(f"{self.extract} extraction requires selector")
        if self.extract == "attribute" and not self.attribute:
            raise ValueError("attribute extraction requires attribute")
        if self.extract == "regex":
            if not self.pattern:
                raise ValueError("regex extraction requires pattern")
            try:
                re.compile(self.pattern)
            except re.error as exc:
                raise ValueError(f"invalid extraction regex: {exc}") from exc
        return self


class Condition(BaseModel):
    """A checkable predicate over page state (rev 4 §4 condition kinds)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: ConditionKind
    value: str | None = None
    selector: SelectorObject | None = None
    op: ExtractOp | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> Condition:
        if self.kind in {"url_matches", "text_present"} and not self.value:
            raise ValueError(f"{self.kind} condition requires value")
        if self.kind == "selector_visible" and self.selector is None:
            raise ValueError("selector_visible condition requires selector")
        if self.kind == "extract_evidence" and self.op is None:
            raise ValueError("extract_evidence condition requires op")
        return self


# ── value references ─────────────────────────────────────────────────────────────

SecretKind = Literal["password", "totp_seed", "api_key", "token", "text"]


class InputRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)
    input_ref: str = Field(alias="inputRef", min_length=1)


class SecretRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)
    secret_ref: str = Field(alias="secretRef", min_length=1)


class LiteralValue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    literal: str | int | float | bool


ValueRef = InputRef | SecretRef | LiteralValue


class SecretDecl(BaseModel):
    """A secret the recipe needs — schema metadata, not a naming convention (rev 4)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(min_length=1)
    secret_kind: SecretKind = "text"


# ── environment ──────────────────────────────────────────────────────────────────


class BrowserViewport(BaseModel):
    """Pinned viewport applied when a browser context is launched."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    width: int = Field(default=1440, ge=320, le=7680)
    height: int = Field(default=900, ge=240, le=4320)


class BrowserEnvironment(BaseModel):
    """Provider-neutral launch settings pinned per recipe (rev 4 §13)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    headless: bool = False
    viewport: BrowserViewport = Field(default_factory=BrowserViewport)
    accept_downloads: bool = True
    locale: str | None = None
    timezone_id: str | None = None
    user_agent: str | None = None
    chromium_args: tuple[str, ...] = ()


# ── failures / portal markers ────────────────────────────────────────────────────


class BrowserFailureClass(StrEnum):
    """The §8 classification ladder, in precedence order."""

    RECIPE_NOT_FOUND = "recipe_not_found"
    BROWSER_CRASHED = "browser_crashed"
    NET_TRANSIENT = "net_transient"
    SESSION_EXPIRED = "session_expired"
    BOT_WALL = "bot_wall"
    GEO_BLOCKED = "geo_blocked"
    ACCESS_DENIED = "access_denied"
    CAPTCHA_REQUIRED = "captcha_required"
    BUSINESS_VALIDATION = "business_validation"
    SIDE_EFFECT_UNKNOWN = "side_effect_unknown"
    RESOURCE_LIMIT = "resource_limit"
    SELECTOR_DRIFT = "selector_drift"
    UNKNOWN = "unknown_browser_failure"


class PortalMarkers(BaseModel):
    """Per-portal marker sets the classifier consults for classes 3-8 (data, §8)."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    session_expired: tuple[Condition, ...] = Field(default=(), alias="sessionExpired")
    access_denied: tuple[Condition, ...] = Field(default=(), alias="accessDenied")
    captcha_required: tuple[Condition, ...] = Field(default=(), alias="captchaRequired")
    business_validation: tuple[Condition, ...] = Field(default=(), alias="businessValidation")
    bot_wall: tuple[Condition, ...] = Field(default=(), alias="botWall")
    geo_blocked: tuple[Condition, ...] = Field(default=(), alias="geoBlocked")


# ── recipe body / envelope / pin ────────────────────────────────────────────────

RECIPE_SCHEMA = "recipe.v1"
StepMethod = Literal[
    "goto", "click", "fill", "select", "press", "wait_for",
    "extract", "download", "upload", "switch_tab", "handle_alert", "assert",
]
ScreenshotPolicy = Literal["allowed", "masked", "forbidden"]
RecipeStatus = Literal["draft", "promoted", "disabled"]

_ELEMENT_METHODS = frozenset(
    {"click", "fill", "select", "press", "wait_for", "extract", "upload"}
)


class DownloadTrigger(BaseModel):
    """The action that initiates a download; wrapped in expect_download (rev 4 §4)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    selectors: tuple[SelectorObject, ...] = Field(min_length=1)


class RecipeStep(BaseModel):
    """One scripted step. Element steps carry a selector ladder; args are ValueRefs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    method: StepMethod
    description: str = ""
    selectors: tuple[SelectorObject, ...] = ()
    args: tuple[ValueRef, ...] = ()
    target_text: str | None = None
    container_hint: str | None = None
    when_present: Condition | None = None
    preconditions: tuple[Condition, ...] = ()
    postconditions: tuple[Condition, ...] = ()
    side_effecting: bool = False
    into: str | None = None
    extract_op: ExtractOp | None = None
    trigger: DownloadTrigger | None = None

    @property
    def needs_ladder(self) -> bool:
        return self.method in _ELEMENT_METHODS

class RecipeBudgets(BaseModel):
    """Resource ceilings enforced by the executor (rev 4 §13)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    recipe_timeout_ms: int = Field(default=600000, ge=1000)
    step_timeout_ms: int = Field(default=30000, ge=100)
    max_navigations: int = Field(default=30, ge=1)
    max_tabs: int = Field(default=4, ge=1)
    max_download_bytes: int = Field(default=52428800, ge=1)


class RecipeBody(BaseModel):
    """The canonical body — the digest is computed over this (rev 4 §4)."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    schema_: Literal["recipe.v1"] = Field(default="recipe.v1", alias="schema")
    environment: BrowserEnvironment
    allowed_origins: tuple[str, ...] = Field(alias="allowedOrigins")
    requires: tuple[str, ...]
    portal_markers: PortalMarkers = Field(alias="portalMarkers")
    budgets: RecipeBudgets
    screenshots: ScreenshotPolicy
    input_schema: dict[str, Any] = Field(alias="input_schema")
    secrets: tuple[SecretDecl, ...] = ()
    sensitive_selectors: tuple[SelectorObject, ...] = ()
    steps: tuple[RecipeStep, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_input_schema(self) -> RecipeBody:
        try:
            Draft202012Validator.check_schema(self.input_schema)
        except Exception as exc:
            raise ValueError(f"input_schema is not valid JSON Schema: {exc}") from exc
        return self


class RecipeEnvelope(BaseModel):
    """DB row / wire shape. ``sha256`` is over the canonical body (rev 4 §4)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    recipe_id: str = Field(min_length=1)
    portal: str = Field(min_length=1)
    action: str = Field(min_length=1)
    version: int = Field(ge=1)
    status: RecipeStatus
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    body: RecipeBody


class RecipePin(BaseModel):
    """What a run_plan op carries; verified against the fetched envelope at run start."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    recipe_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


__all__ = [
    "RECIPE_SCHEMA",
    "BrowserEnvironment",
    "BrowserFailureClass",
    "BrowserViewport",
    "Condition",
    "ConditionKind",
    "DownloadTrigger",
    "ExtractKind",
    "ExtractOp",
    "InputRef",
    "LiteralValue",
    "PortalMarkers",
    "RecipeBody",
    "RecipeBudgets",
    "RecipeEnvelope",
    "RecipePin",
    "RecipeStatus",
    "RecipeStep",
    "ScreenshotPolicy",
    "SecretDecl",
    "SecretKind",
    "SecretRef",
    "InputRef",
    "SelectorObject",
    "SelectorStrategy",
    "StepMethod",
    "ValueRef",
]
