"""Definition in, agent out. The whole product is these two functions.

A prebuilt agent and one a customer built this morning are the same code path: both
are a dict with instructions, an output schema and a list of granted capabilities.
If there were per-agent Python here, that would not be true.

Nothing in this module may be imported by `workflow.py`.
"""

from __future__ import annotations

import dataclasses
import json
import re
from typing import Any

from pydantic_ai import Agent, DeferredToolRequests, DeferredToolResults, ModelRetry, StructuredDict
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.models import Model
from pydantic_ai.tools import RunContext, ToolDefinition
from pydantic_ai.toolsets import ExternalToolset, ToolsetTool

from . import config, validate

TOOLSET_ID = "capabilities"


class CapabilityToolset(ExternalToolset[Any]):
    """The granted capabilities, held as tool definitions with no implementation.

    `ExternalToolset.call_tool` raises `NotImplementedError`, which is the guarantee
    that this process cannot execute a capability even by accident — every call has
    to come back out as a deferred request and go through an activity.

    The one override: upstream's `get_tools` rewrites every definition to
    `kind='external'`, which would flatten approval-gated capabilities into the same
    bucket as the rest and leave `DeferredToolRequests.approvals` permanently empty.
    We put the declared kind back.
    """

    async def get_tools(self, ctx: RunContext[Any]) -> dict[str, ToolsetTool[Any]]:
        tools = await super().get_tools(ctx)
        declared = {d.name: d.kind for d in self.tool_defs}
        return {
            name: dataclasses.replace(
                tool, tool_def=dataclasses.replace(tool.tool_def, kind=declared[name])
            )
            for name, tool in tools.items()
        }


#: Both OpenAI and Anthropic constrain a tool name to `^[a-zA-Z0-9_-]+$`. Every
#: RepKate capability_ref is dotted (`transform.jsonata.apply`), so the ref CANNOT
#: be the name the model sees — OpenAI 400s the request outright. The ref stays the
#: contract everywhere else; this is only what the model is shown.
_ILLEGAL_IN_TOOL_NAME = re.compile(r"[^a-zA-Z0-9_-]")


def tool_name(capability_ref: str) -> str:
    return _ILLEGAL_IN_TOOL_NAME.sub("_", capability_ref)


def refs_by_tool_name(granted: list[dict[str, Any]]) -> dict[str, str]:
    """Model-facing name → the real capability_ref, so the workflow still checks the
    ref it granted and not a mangled one."""
    by_name = {tool_name(c["capability_ref"]): c["capability_ref"] for c in granted}
    if len(by_name) != len({c["capability_ref"] for c in granted}):
        # `a.b` and `a_b` would become one tool, and the model's choice between them
        # would silently run the wrong capability. Refuse rather than guess.
        raise ValueError(f"granted capabilities collide once named for a model: {sorted(by_name)}")
    return by_name


def tool_definitions(granted: list[dict[str, Any]]) -> list[ToolDefinition]:
    """One granted capability becomes one tool, named as the provider allows."""
    refs_by_tool_name(granted)  # raise on a collision before the model ever sees one
    return [
        ToolDefinition(
            name=tool_name(c["capability_ref"]),
            description=c.get("description"),
            parameters_json_schema=c.get("input_schema") or {"type": "object", "properties": {}},
            kind="unapproved" if c.get("requires_approval") else "external",
            # Left to pydantic-ai, `strict` is INFERRED true and the schema is
            # rewritten with `additionalProperties: false` throughout. OpenAI then
            # demands a `type` on every property and `additionalProperties: false`
            # on every object — which a free-form argument cannot supply:
            # `transform.jsonata.apply.data` is arbitrary JSON by definition. A
            # catalog schema is authored for a connector, not for a provider's
            # strict dialect, so this is off for every capability rather than a
            # rule each connector author has to know.
            strict=False,
        )
        for c in granted
    ]


def build(defn: dict[str, Any], granted: list[dict[str, Any]], model: Model | str | None = None) -> Agent:
    output_schema = defn.get("output_schema") or {}
    agent = Agent(
        model=model or config.model_for(defn.get("model")),
        instructions=defn["instructions"],
        toolsets=[CapabilityToolset(tool_definitions(granted), id=TOOLSET_ID)],
        # Two ways for a turn to end: the answer, or a batch of tool calls somebody
        # else has to run. Both are outputs, which is what makes the loop a loop.
        output_type=[
            StructuredDict(output_schema, name="output") if output_schema else dict,
            DeferredToolRequests,
        ],
    )

    # ModelRetry sends the faults back to the model, but once the retries run out
    # pydantic-ai raises "Exceeded maximum output retries" and the faults are gone.
    # Keeping them here is what lets the run fail with a reason somebody can act on.
    agent.last_output_problems = []  # type: ignore[attr-defined]

    @agent.output_validator
    def _matches_output_schema(output: Any) -> Any:
        # StructuredDict hands the model a shape and checks nothing that comes back;
        # neither does Tool.from_schema. The SDK gives us the shape, not the guarantee.
        if isinstance(output, DeferredToolRequests):
            return output
        problems = validate.errors(output_schema, output)
        agent.last_output_problems = problems  # type: ignore[attr-defined]
        if problems:
            raise ModelRetry("output does not match the schema: " + "; ".join(problems))
        return output

    return agent


def capability_toolset(agent: Agent) -> CapabilityToolset:
    """The granted capabilities, past the agent's own (always empty) function toolset."""
    return next(t for t in agent.toolsets if isinstance(t, CapabilityToolset))


async def turn(
    defn: dict[str, Any],
    granted: list[dict[str, Any]],
    history: list[dict[str, Any]] | None,
    results: dict[str, Any] | None,
    inputs: dict[str, Any] | None = None,
    model: Model | str | None = None,
) -> dict[str, Any]:
    """One pass of the model. Everything is JSON in and JSON out, because both ends of
    this call are a Temporal payload.
    """
    agent = build(defn, granted, model)
    messages = ModelMessagesTypeAdapter.validate_python(history) if history else None
    try:
        result = await agent.run(
            # The run's input is the first user turn and only the first: after that
            # the conversation carries it.
            user_prompt=None if messages else json.dumps(inputs or {}, default=str),
            message_history=messages,
            deferred_tool_results=_results(results),
        )
    except UnexpectedModelBehavior as error:
        problems = agent.last_output_problems  # type: ignore[attr-defined]
        if not problems:
            raise
        raise validate.SchemaError("output", problems) from error

    output = result.output
    deferred = isinstance(output, DeferredToolRequests)
    usage = result.usage
    refs = refs_by_tool_name(granted)
    return {
        "history": ModelMessagesTypeAdapter.dump_python(result.all_messages(), mode="json"),
        "calls": [_call(c, refs) for c in (output.calls if deferred else [])],
        "approvals": [_call(c, refs) for c in (output.approvals if deferred else [])],
        "output": None if deferred else output,
        # `usage.cost` is priced by genai-prices from the model id, so an unpriced
        # model reports zero rather than lying — see the gap noted in README.md.
        "cost_usd": float(usage.cost or 0),
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
    }


def _call(part: Any, refs: dict[str, str]) -> dict[str, Any]:
    # An ungranted name maps to itself, so `workflow._granted` still rejects it.
    return {
        "tool_call_id": part.tool_call_id,
        "capability_ref": refs.get(part.tool_name, part.tool_name),
        "input": part.args_as_dict(),
    }


def _results(results: dict[str, Any] | None) -> DeferredToolResults | None:
    if not results:
        return None
    return DeferredToolResults(
        calls=results.get("calls") or {}, approvals=results.get("approvals") or {}
    )
