"""The self-check: one real definition, compiled.

Everything here is offline — `FunctionModel` stands in for the provider — so this
runs in CI with no key and no Temporal.
"""

from __future__ import annotations

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from repkate_agents import compile, quota, registry, validate

DEFN = {
    "capability_ref": "agent.test",
    "instructions": "reconcile the thing",
    "output_schema": {
        "type": "object",
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
    },
}
GRANTED = [
    {
        "capability_ref": "transform.jsonata.apply",
        "description": "compute",
        "input_schema": {"type": "object", "properties": {"expression": {"type": "string"}}},
    },
    {
        "capability_ref": "connector.slack.send",
        "description": "send",
        "input_schema": {"type": "object", "properties": {"text": {"type": "string"}}},
        "requires_approval": True,
    },
]


def test_the_prebuilt_definition_loads_and_compiles():
    definition = registry.get("agent.gst.reconcile")
    assert definition is not None
    agent = compile.build(
        definition.model_dump(), [c.model_dump() for c in definition.capabilities], model="test"
    )
    toolset = compile.capability_toolset(agent)
    assert toolset.id == compile.TOOLSET_ID
    # The model-facing NAME, not the ref: providers reject dots.
    assert [t.name for t in toolset.tool_defs] == ["transform_jsonata_apply"]
    # Every figure in a tax filing comes from a computed value, so the one grant is
    # the one that computes.
    assert "transform.jsonata.apply" in definition.instructions


def test_granted_capabilities_become_tools_of_the_right_kind():
    tools = compile.tool_definitions(GRANTED)
    assert [(t.name, t.kind) for t in tools] == [
        ("transform_jsonata_apply", "external"),
        # Upstream's ExternalToolset flattens this to 'external'; CapabilityToolset
        # puts it back, which is the only reason approvals are ever populated.
        ("connector_slack_send", "unapproved"),
    ]
    assert tools[0].parameters_json_schema == GRANTED[0]["input_schema"]


async def test_a_granted_capability_cannot_be_executed_in_this_process():
    """The guarantee: the runner holds tool definitions, never implementations."""
    toolset = compile.CapabilityToolset(compile.tool_definitions(GRANTED))
    with pytest.raises(NotImplementedError):
        await toolset.call_tool("transform_jsonata_apply", {}, None, None)


def test_limits_are_a_ceiling_a_definition_can_lower_but_not_raise():
    from repkate_agents import config

    assert quota.limits({})["max_steps"] == config.MAX_STEPS
    assert quota.limits({"limits": {"max_steps": 3}})["max_steps"] == 3
    assert quota.limits({"limits": {"max_steps": 10_000}})["max_steps"] == config.MAX_STEPS
    assert quota.limits({"limits": {"max_spend_usd": 999.0}})["max_spend_usd"] == config.MAX_SPEND_USD


async def test_a_turn_splits_deferred_calls_from_approvals_and_resumes_on_their_results():
    seen: list[AgentInfo] = []

    def respond(messages, info: AgentInfo) -> ModelResponse:
        seen.append(info)
        if len(seen) == 1:
            return ModelResponse(
                parts=[
                    ToolCallPart("transform_jsonata_apply", {"expression": "$sum(a)"}, tool_call_id="c1"),
                    ToolCallPart("connector_slack_send", {"text": "done"}, tool_call_id="a1"),
                ]
            )
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"ok": True}, tool_call_id="o1")])

    model = FunctionModel(respond)

    first = await compile.turn(DEFN, GRANTED, None, None, {"rows": []}, model)
    assert first["output"] is None
    assert [c["capability_ref"] for c in first["calls"]] == ["transform.jsonata.apply"]
    assert [c["capability_ref"] for c in first["approvals"]] == ["connector.slack.send"]
    assert first["calls"][0]["input"] == {"expression": "$sum(a)"}

    # An approved call's result comes back as a plain call result: pydantic-ai
    # matches on tool_call_id, so the workflow runs the capability itself rather
    # than handing an approval back and waiting another round trip for it.
    second = await compile.turn(
        DEFN,
        GRANTED,
        first["history"],
        {"calls": {"c1": {"value": 12}, "a1": {"ok": True}}, "approvals": {}},
        None,
        model,
    )
    assert second["output"] == {"ok": True}
    assert second["calls"] == [] and second["approvals"] == []


async def test_an_output_that_does_not_match_the_schema_is_retried_then_refused():
    """StructuredDict gives us the shape; the output validator gives us the guarantee."""
    attempts = []

    def respond(messages, info: AgentInfo) -> ModelResponse:
        attempts.append(1)
        return ModelResponse(
            parts=[ToolCallPart(info.output_tools[0].name, {"ok": "yes please"}, tool_call_id=f"o{len(attempts)}")]
        )

    with pytest.raises(validate.SchemaError) as caught:
        await compile.turn(DEFN, [], None, None, {}, FunctionModel(respond))
    assert len(attempts) > 1, "a bad output must be sent back to the model before it is refused"
    assert caught.value.reason == "output"
    assert any("ok" in problem for problem in caught.value.errors)


def test_a_tool_name_is_legal_for_a_provider_and_maps_back_to_its_ref():
    """The bug this pins: a dotted ref sent as a tool name is a 400 from OpenAI
    (`string does not match pattern '^[a-zA-Z0-9_-]+$'`) and from Anthropic, so
    EVERY agent holding any capability failed on its first model call."""
    import re as _re

    names = [t.name for t in compile.tool_definitions(GRANTED)]
    assert all(_re.fullmatch(r"[a-zA-Z0-9_-]+", n) for n in names), names
    # The ref is still what leaves the turn, so the grant check is unchanged.
    assert compile.refs_by_tool_name(GRANTED)["transform_jsonata_apply"] == "transform.jsonata.apply"


def test_capabilities_that_collide_once_named_are_refused():
    """`a.b` and `a_b` become one tool; picking one would run the wrong capability."""
    with pytest.raises(ValueError, match="collide"):
        compile.tool_definitions([{"capability_ref": "a.b"}, {"capability_ref": "a_b"}])
