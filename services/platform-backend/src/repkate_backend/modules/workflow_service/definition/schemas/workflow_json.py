"""Fixed workflow JSON contract for workflow orchestration."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal, Self, cast, get_args

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from repkate_backend.modules.workflow_service.mapping import classify, validate_output_values

from ..types import JsonObject, JsonValue

#: The two formats this codebase can read, and the discriminator between them.
#: Required on every document ever stored, which is why it needs no stamping,
#: no migration and no read-path hook to be trusted as the discriminator.
CURRENT_SCHEMA_VERSION = "workflow.v1"
AGENT_SCHEMA_VERSION = "agent_workflow.v1"
CapabilityCategory = Literal[
    "connector",
    "mcp",
    "browser",
    "ai_agent",
    "agent",
    "human",
    "logic",
    "artifact",
    "transform",
]
_CAPABILITY_CATEGORIES = frozenset(get_args(CapabilityCategory))
StepKind = Literal["browser", "connector", "artifact", "human", "extraction"]
#: What to do when a step fails, AFTER Temporal has exhausted its own retries of
#: transient errors. Exactly the three the engine implements (`OnFailure.java`) —
#: this list, `plan.py::_on_failure` and the Java enum must stay identical, and
#: this one is the source.
#:
#: It used to read `fail | retry | human_takeover | notify`, neither of which the
#: engine knows, so the compiler quietly turned both into `fail` — and `skip`,
#: the one that means "carry on without this step", could not be authored at all.
#: That is how 58 steps meant to keep going were stopping the run instead.
FailureStrategy = Literal["fail", "skip", "human_takeover"]
InputType = Literal["string", "number", "boolean", "date", "datetime", "file", "json"]
ToolTargetType = Literal[
    "portal",
    "connector",
    "mcp",
    "ai_agent",
    "agent",
    "artifact",
    "human",
    "logic",
    "transform",
    "extraction",
]
#: What kind of thing satisfies a requirement.
RequirementKind = Literal["profile", "credential", "integration", "input", "otp", "approval"]
#: When a requirement must be satisfied — "provision" (eager, before the runtime
#: is provisioned) or "runtime" (lazy, fetched just-in-time, e.g. OTP / per-run input).
ResolveAt = Literal["provision", "runtime"]

UNSAFE_SUBSTEP_KEYS = frozenset(
    {"selector", "xpath", "css", "click", "wait_for_selector", "javascript", "script"}
)
MAP_V1_PARAMS_DESCRIPTION = (
    'map.v1 object. Each value is a JSON literal ("is:unread"), a whole-value '
    'reference ("{{$.steps.read.output.messages}}" — keeps its native type), text '
    'with references interpolated ("Subject: {{$.steps.read.output.subject}}"), or '
    "{$coalesce: [ref, ref]}. Nested literal objects/arrays are allowed."
)
#: A reference is written inline in the string, so any string may carry one.
_REF_STRING_SCHEMA: dict[str, object] = {"type": "string", "minLength": 1}
_COALESCE_OBJECT_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "$coalesce": {
            "type": "array",
            "items": _REF_STRING_SCHEMA,
            "minItems": 2,
        }
    },
    "required": ["$coalesce"],
    "additionalProperties": False,
}
_MAPPING_VALUE_SCHEMA: dict[str, object] = {
    "anyOf": [
        {"type": "string"},
        {"type": "number"},
        {"type": "integer"},
        {"type": "boolean"},
        {"type": "null"},
        _COALESCE_OBJECT_SCHEMA,
        {"type": "array"},
        {"type": "object", "not": {"required": ["$coalesce"]}},
    ]
}
_MAP_V1_PARAMS_SCHEMA: dict[str, object] = {
    "type": "object",
    "additionalProperties": _MAPPING_VALUE_SCHEMA,
}
MapV1Params = Annotated[JsonObject, WithJsonSchema(_MAP_V1_PARAMS_SCHEMA)]
#: Published outputs must reference something — a bare literal is not an output.
_MAP_V1_OUTPUTS_SCHEMA: dict[str, object] = {
    "type": "object",
    "additionalProperties": {"anyOf": [_REF_STRING_SCHEMA, _COALESCE_OBJECT_SCHEMA]},
}
MapV1Outputs = Annotated[JsonObject, WithJsonSchema(_MAP_V1_OUTPUTS_SCHEMA)]


class WorkflowFailurePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: FailureStrategy = "fail"
    notify: bool = False


class WorkflowSettings(BaseModel):
    """Document-wide execution policy."""

    model_config = ConfigDict(extra="forbid")

    #: How a condition treats an operand whose type doesn't match its operator.
    #: True: refuse and say so. False: coerce where sensible. It matters because
    #: `"10" > "9"` is False as text and True as numbers, and a connector
    #: returning a stringified number is ordinary — guessing silently is how a
    #: threshold quietly stops firing and nobody finds out.
    strict_types: bool = True


class WorkflowInputSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=120)
    type: InputType = "string"
    kind: Literal["scalar", "object", "artifact"] | None = None
    required: bool = True
    label: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=500)
    default: JsonValue = None


class WorkflowToolTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ToolTargetType
    name: str = Field(..., min_length=1, max_length=120)
    display_name: str = Field(..., min_length=1, max_length=200)
    url: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_url(self) -> WorkflowToolTarget:
        if self.type == "portal":
            if not self.url:
                raise ValueError("portal tool target requires url")
            if not self.url.startswith(("https://", "http://")):
                raise ValueError("portal tool target url must be http(s)")
        return self


class WorkflowSubstep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=120)
    name: str | None = Field(default=None, max_length=200)
    type: str | None = Field(default=None, min_length=3, max_length=120)
    connector: str | None = Field(default=None, min_length=1, max_length=120)
    portal: str | None = Field(default=None, max_length=120)
    action: str | None = Field(default=None, max_length=160)
    connector_ref: str | None = Field(default=None, max_length=160)
    credential_ref: str | None = Field(default=None, max_length=160)
    profile_ref: str | None = Field(default=None, max_length=160)
    required_refs: list[str] = Field(default_factory=list, max_length=20)
    input: MapV1Params = Field(default_factory=dict, description=MAP_V1_PARAMS_DESCRIPTION)
    output: JsonObject = Field(default_factory=dict)

    @field_validator("input", "output")
    @classmethod
    def reject_low_level_keys(cls, value: JsonObject) -> JsonObject:
        unsafe = UNSAFE_SUBSTEP_KEYS.intersection(value)
        if unsafe:
            raise ValueError(
                "workflow substep contains unsafe low-level keys: " + ", ".join(sorted(unsafe))
            )
        _reject_placeholder_strings(value)
        return value

    @model_validator(mode="after")
    def validate_identity(self) -> WorkflowSubstep:
        if self.type:
            return self
        if self.connector and self.action:
            return self
        raise ValueError("workflow substep requires either type or connector+action")


class WorkflowStep(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(..., min_length=1, max_length=120)
    category: CapabilityCategory | None = None
    provider: str | None = Field(default=None, min_length=1, max_length=120)
    action: str | None = Field(default=None, min_length=1, max_length=160)
    #: `category.provider.action`. NOT to be called `capability`: the catalog
    #: already uses that name for the two-segment `provider.action` form, and one
    #: word meaning two different shapes is exactly the ambiguity to avoid.
    capability_ref: str | None = Field(
        default=None,
        min_length=3,
        max_length=240,
        validation_alias=AliasChoices("capabilityRef", "capability_ref"),
        serialization_alias="capabilityRef",
    )
    #: Exact catalog version selected when the draft is saved. The authoring
    #: model chooses a capability, while the catalog chooses its version.
    capability_version: str | None = Field(
        default=None,
        pattern=r"^[1-9][0-9]*$",
        validation_alias=AliasChoices("capabilityVersion", "capability_version"),
        serialization_alias="capabilityVersion",
    )
    purpose: str | None = Field(default=None, min_length=1, max_length=500)
    name: str | None = Field(default=None, max_length=200)
    input: MapV1Params = Field(default_factory=dict, description=MAP_V1_PARAMS_DESCRIPTION)
    #: field -> JSON type, copied from the capability's catalog output_schema at
    #: save time (like `requirements`). Never authored: making the model invent
    #: these doubles the catalog facts it has to get right, and it gets them wrong.
    output: JsonObject = Field(default_factory=dict)
    credential_ref: str | None = Field(default=None, max_length=160)
    profile_ref: str | None = Field(default=None, max_length=160)
    required_refs: list[str] = Field(default_factory=list, max_length=20)
    when: JsonObject | None = Field(
        default=None,
        description=("map.v1 boolean tree: {ref,equals}, {all:[...]}, {any:[...]}, or {not:{...}}"),
    )
    #: Flow pointers. A step either continues (`next`) or branches (`then`/`else`),
    #: never both. Any of them being absent means that path runs nothing further —
    #: so "only do X if Y" is a `then` with no `else`. Nothing pointing at a step
    #: leaves it unguarded, which is why a plain linear document needs no pointers.
    next: str | None = Field(
        default=None, min_length=1, max_length=120,
        description="Step id to continue with; omit to end this path",
    )
    then_: str | None = Field(
        default=None, min_length=1, max_length=120,
        validation_alias="then",
        serialization_alias="then",
        description="Step id when the condition passes; only on logic.condition steps",
    )
    else_: str | None = Field(
        default=None, min_length=1, max_length=120,
        validation_alias="else",
        serialization_alias="else",
        description="Step id when the condition fails; only on logic.condition steps",
    )
    skip: bool = False
    kind: StepKind | None = None
    tool: WorkflowToolTarget | None = None
    substeps: list[WorkflowSubstep] = Field(default_factory=list)
    on_failure: WorkflowFailurePolicy = Field(default_factory=WorkflowFailurePolicy)

    @field_validator("input", "output")
    @classmethod
    def reject_low_level_keys(cls, value: JsonObject) -> JsonObject:
        unsafe = UNSAFE_SUBSTEP_KEYS.intersection(value)
        if unsafe:
            raise ValueError(
                "workflow step contains unsafe low-level keys: " + ", ".join(sorted(unsafe))
            )
        _reject_placeholder_strings(value)
        return value

    @model_validator(mode="after")
    def validate_pointers(self) -> WorkflowStep:
        """Step-local pointer shape. Whether the targets EXIST, and whether the
        graph is acyclic, is `lower_pointers`' job — this only checks the parts
        knowable from one step, so the two never duplicate a rule."""
        if self.next is not None and (self.then_ is not None or self.else_ is not None):
            raise ValueError(
                f"step {self.id!r} has both `next` and `then`/`else` — a step either "
                "continues or branches, not both"
            )
        return self

    @model_validator(mode="after")
    def validate_identity(self) -> WorkflowStep:
        if self.capability_ref:
            category, provider, action = _capability_identity(self.capability_ref)
            supplied = (self.category, self.provider, self.action)
            expected = (category, provider, action)
            if any(value is not None for value in supplied) and supplied != expected:
                raise ValueError(
                    "workflow step category/provider/action must match capabilityRef "
                    f"{self.capability_ref!r}"
                )
            self.category = category
            self.provider = provider
            self.action = action
            return self
        if self.category and self.provider and self.action:
            return self
        if self.substeps:
            return self
        raise ValueError(
            "workflow step requires capability_ref/category+provider+action or substeps"
        )


def _capability_identity(value: str) -> tuple[CapabilityCategory, str, str]:
    parts = value.split(".")
    if len(parts) != 3 or parts[0] not in _CAPABILITY_CATEGORIES:
        raise ValueError("capabilityRef must use category.provider.action")
    return cast(CapabilityCategory, parts[0]), parts[1], parts[2]


class WorkflowRequirement(BaseModel):
    """One thing the workflow needs, rolled up from substep refs + inputs.

    ``resolve_at`` is the timing: ``provision`` requirements gate provisioning;
    ``runtime`` ones are fetched just-in-time during execution (OTP, per-run input,
    a credential the user supplies later). ``ref`` is the stable *logical* key
    (e.g. ``credential_ref:whatsapp``) — never a concrete credential id, so the
    workflow survives credential rotation.
    """

    model_config = ConfigDict(extra="forbid")

    ref: str = Field(..., min_length=1, max_length=200)
    kind: RequirementKind
    provider_ref: str | None = Field(default=None, min_length=1, max_length=300)
    required: bool = True
    resolve_at: ResolveAt = "provision"
    label: str | None = Field(default=None, max_length=200)


#: The one trigger capability that exists today. A cron trigger authored in
#: `triggers[]` projects onto the legacy `scheduler` field, which the activator,
#: readiness check and scheduler table still read.
SCHEDULE_CAPABILITY = "logic.schedule.cron"


class WorkflowTrigger(BaseModel):
    """What starts a workflow — the same shape as a step, deliberately.

    Activation dispatches on `capability_ref`, so a second trigger type is a
    catalog row plus an activator. The previous design keyed activation off
    top-level FIELD names (`scheduler`), which made every new trigger a schema
    change; this does not.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(..., min_length=1, max_length=120)
    capability_ref: str = Field(
        ...,
        min_length=3,
        max_length=240,
        validation_alias=AliasChoices("capabilityRef", "capability_ref"),
        serialization_alias="capabilityRef",
    )
    input: MapV1Params = Field(default_factory=dict, description=MAP_V1_PARAMS_DESCRIPTION)
    #: Stamped from the catalog, like a step's. Never authored.
    output: JsonObject = Field(default_factory=dict)


class WorkflowScheduler(BaseModel):
    """The workflow's declared recurring schedule (optional).

    Set at compose time (explicit UI schedule, or parsed from the prompt); the
    Schedule node materializes it into the scheduler table (the live store). Lives
    in ``workflow_json`` so it's versioned + persisted with the workflow definition.
    """

    model_config = ConfigDict(extra="forbid")

    cron_expression: str = Field(..., min_length=1, max_length=200)
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    input_json: JsonObject | None = None


class AgentTool(BaseModel):
    """One capability the agent is allowed to call, as the model will see it."""

    model_config = ConfigDict(extra="forbid")

    capability_ref: str = Field(..., min_length=3, max_length=240)
    #: What the tool is called in the agent's prompt. Absent ⇒ the capability's
    #: own display name.
    name: str | None = Field(default=None, max_length=120)
    #: Values the AUTHOR fixed. Pinned keys are removed from the schema the model
    #: sees, so pinning is how a decision is taken away from the agent rather
    #: than merely suggested to it.
    pinned_input: JsonObject = Field(default_factory=dict)
    #: Ask the user before this tool runs. Authored, or derived at save from the
    #: capability's own `safety` — see `agentic_workflow/derive.py`, which is why
    #: nothing here can turn a catalog-derived requirement off.
    requires_approval: bool = False


class AgentLimits(BaseModel):
    """The ceilings a run stops at. Each is a hard stop, not a warning: an agent
    decides its own next move, so the only place its cost is bounded is here."""

    model_config = ConfigDict(extra="forbid")

    max_steps: int = Field(default=25, ge=1, le=100)
    max_spend_usd: Decimal = Field(default=Decimal("1"), ge=0)
    deadline_sec: int = Field(default=900, ge=1)
    #: How long a pending approval waits before the run gives up on it. A minute
    #: is the floor — anything shorter expires before a person can read it.
    approval_timeout_sec: int = Field(default=3600, ge=60)


class AgentFailurePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: What hitting a ceiling does: stop and fail, or stop and publish what was
    #: produced so far. A third value (`ask` — come back to the user for more
    #: budget) is planned and deliberately NOT accepted yet: nothing can act on
    #: it, and a document storing it would validate today and behave differently
    #: the day it is implemented.
    on_ceiling: Literal["fail", "complete_partial"] = "fail"


class AgentSpec(BaseModel):
    """What the agent is: prose, the result shape, the tools it may call, and the
    ceilings it runs under. Required by `AgentWorkflowJson`, absent everywhere else.

    `instructions` may be empty HERE so a draft can be saved a piece at a time;
    the validator refuses an agent workflow whose instructions are still blank,
    because an agent with nothing to do is not a thing that can run.
    """

    model_config = ConfigDict(extra="forbid")

    instructions: str = Field(default="", max_length=8000)
    output_schema: JsonObject = Field(default_factory=dict)
    tools: list[AgentTool] = Field(default_factory=list, max_length=50)
    limits: AgentLimits = Field(default_factory=AgentLimits)
    failure_policy: AgentFailurePolicy = Field(default_factory=AgentFailurePolicy)


class WorkflowDocumentBase(BaseModel):
    """Everything the two document kinds genuinely share.

    Never instantiated directly, and rarely annotated — `WorkflowDocument` is the
    discriminated union of the two concrete kinds below, so "a step list AND an
    agent block" is not a combination the type system can express, rather than
    one a validator has to catch after the fact.
    """

    model_config = ConfigDict(extra="forbid")

    workflow_id: str = Field(..., alias="workflowId", min_length=1, max_length=160)
    version: str = Field(..., min_length=1, max_length=50)
    name: str | None = Field(default=None, max_length=200)
    inputs: list[WorkflowInputSpec] = Field(default_factory=list)
    #: Rolled-up manifest of everything the workflow needs (the assembler fills it
    #: from substep refs + inputs). The provision-gate and reverse-lookup index
    #: are both derived from this.
    requirements: list[WorkflowRequirement] = Field(default_factory=list)
    output: MapV1Outputs = Field(default_factory=dict)
    on_failure: WorkflowFailurePolicy = Field(default_factory=WorkflowFailurePolicy)
    settings: WorkflowSettings = Field(default_factory=lambda: WorkflowSettings())
    #: What starts the workflow. Each entry is the same {capability, input} shape
    #: as a step, so adding a webhook or event trigger is a catalog entry plus an
    #: activator — never a schema change. Empty ⇒ the workflow only runs on demand.
    triggers: list[WorkflowTrigger] = Field(default_factory=list)
    #: Declared recurring schedule (set at compose; materialized to the scheduler
    #: table by the Schedule node). Absent ⇒ run-on-demand.
    scheduler: WorkflowScheduler | None = Field(default=None)

    @model_validator(mode="after")
    def project_schedule_trigger(self) -> Self:
        """Fill `scheduler` from a cron entry in `triggers`.

        `triggers[]` is what an author writes; `scheduler` is what the activator,
        readiness check and scheduler table read. Deriving one from the other means
        the two can never disagree — authoring both is rejected rather than merged,
        because picking a winner is how a workflow ends up on a schedule nobody
        wrote.
        """
        cron = [t for t in self.triggers if t.capability_ref == SCHEDULE_CAPABILITY]
        if not cron:
            return self
        if len(cron) > 1:
            raise ValueError(f"only one {SCHEDULE_CAPABILITY} trigger is allowed")
        if self.scheduler is not None:
            raise ValueError(
                f"declare the schedule once — either a {SCHEDULE_CAPABILITY} trigger "
                "or `scheduler`, not both"
            )
        self.scheduler = WorkflowScheduler.model_validate(cron[0].input)
        return self

    @property
    def poll_triggers(self) -> list[WorkflowTrigger]:
        """Triggers the engine's poller drives, i.e. everything except the cron one.

        A property rather than a stored field: the list is entirely determined by
        `triggers`, and storing a second copy is how the two end up disagreeing.
        Named to match `PollActivator.field` so the activation registry can find
        it by name like any other trigger type.
        """
        return [t for t in self.triggers if t.capability_ref != SCHEDULE_CAPABILITY]

    def resolved_scheduler_input_json(self) -> JsonObject | None:
        """Return the input payload a scheduled run can execute without a user.

        Workflow-level defaults provide the baseline and explicit scheduler inputs
        override them. ``None`` is intentionally not a usable default for a required
        runtime input because no user is present when the schedule fires.
        """
        if self.scheduler is None:
            return None
        resolved: JsonObject = {
            input_spec.name: input_spec.default
            for input_spec in self.inputs
            if input_spec.default is not None
        }
        if self.scheduler.input_json:
            resolved.update(self.scheduler.input_json)
        return resolved or None

    def missing_scheduled_inputs(self) -> list[WorkflowInputSpec]:
        """Required runtime inputs a scheduled run cannot resolve autonomously."""
        if self.scheduler is None:
            return []
        resolved = self.resolved_scheduler_input_json() or {}
        return [
            input_spec
            for input_spec in self.inputs
            if input_spec.required and resolved.get(input_spec.name) is None
        ]

    def with_scheduler_inputs(self, values: JsonObject) -> Self:
        """Return a copy with declared scheduled-run inputs merged into the scheduler."""
        if self.scheduler is None or not values:
            return self
        declared = {input_spec.name for input_spec in self.inputs}
        supplied = {
            key: value
            for key, value in values.items()
            if key in declared and value is not None and value != ""
        }
        if not supplied:
            return self
        merged = dict(self.scheduler.input_json or {})
        merged.update(supplied)
        scheduler = self.scheduler.model_copy(update={"input_json": merged})
        return self.model_copy(update={"scheduler": scheduler})

    @field_validator("output")
    @classmethod
    def validate_published_outputs(cls, value: JsonObject) -> JsonObject:
        validate_output_values(value)
        return value


class WorkflowJson(WorkflowDocumentBase):
    """An ORDINARY workflow: an ordered list of capability calls.

    Annotate with this, not `WorkflowDocument`, wherever the code only ever
    handles the ordinary kind — the wiring scanner and the plan compiler both do.
    """

    schema_version: Literal["workflow.v1"] = Field(alias="schemaVersion")
    steps: list[WorkflowStep] = Field(..., min_length=1)


class AgentWorkflowJson(WorkflowDocumentBase):
    """The agent document: prose, tools and ceilings, and no steps at all.

    `agent` is REQUIRED rather than optional because this class only exists for
    documents that have one — there is no such thing as an agent workflow with
    nothing configured behind it.
    """

    schema_version: Literal["agent_workflow.v1"] = Field(alias="schemaVersion")
    agent: AgentSpec


#: EITHER kind. `schemaVersion` is the discriminator: required on every document
#: ever stored, so nothing has to be stamped, migrated or hooked on read for this
#: to work. Annotate with this only where the code genuinely handles both.
WorkflowDocument = Annotated[
    WorkflowJson | AgentWorkflowJson, Field(discriminator="schema_version")
]
#: An alias, not a class: annotations are all it is for. Turning a stored
#: document into objects is `workflow_service.kinds.parse`, which hands back the
#: kind alongside it — see that module's docstring.


def _reject_placeholder_strings(value: JsonValue) -> None:
    """A placeholder-looking string must never survive as a literal — that is how a
    step ends up sending `{{subject}}` to a channel instead of the subject.

    `{{$.path}}` is the reference form, so those are PARSED (classify raises on a
    malformed one). Other placeholder dialects have no meaning here and are still
    rejected outright rather than shipped as text.
    """
    if isinstance(value, str):
        if "${" in value or value.startswith(("$inputs.", "$steps.")):
            raise ValueError(
                f"{value!r} looks like a placeholder. Reference a value with "
                '"{{$.inputs.<name>}}" or "{{$.steps.<id>.output.<field>}}".'
            )
        # An unbraced `$.inputs`/`$.steps` is the near-miss: it reads as a reference
        # but parses as text, so the step compares or sends the path itself. Silent,
        # and indistinguishable from a working workflow until someone reads the
        # output. Matched on the two reference roots specifically — a bare `$.` also
        # opens a JSONata expression, which is not a mistake.
        if value.startswith(("$.inputs", "$.steps")) and "{{" not in value:
            raise ValueError(
                f"{value!r} starts with '$.' but is not wrapped in braces, so it "
                f'would be used as literal text. Write "{{{{{value}}}}}" instead.'
            )
        if "{{" in value:
            classify(value)  # raises MappingSyntaxError when it is not a real ref
        return
    if isinstance(value, list):
        for item in value:
            _reject_placeholder_strings(item)
        return
    if isinstance(value, dict):
        for item in value.values():
            _reject_placeholder_strings(item)
