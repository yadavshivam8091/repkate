"""Writes need a card, enforced in one place (agents/toolbox/policy.py): every tool
is classified, and while a tool runs its ports refuse writes it may not make."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from pydantic_ai import Agent, DeferredToolRequests, RunContext
from pydantic_ai.exceptions import ApprovalRequired
from pydantic_ai.models.test import TestModel
from pydantic_ai.tools import DeferredToolResults, ToolApproved
from tests.fakes import FakeModelProvider

from repkate_backend.modules.conversation_service_v1.agents.intent import IntentAgent
from repkate_backend.modules.conversation_service_v1.agents.registry import AGENTS
from repkate_backend.modules.conversation_service_v1.agents.toolbox import policy
from repkate_backend.modules.conversation_service_v1.agents.toolbox.policy import (
    ToolPolicy,
    guarded,
)


def test_every_tool_of_every_agent_is_classified_once():
    built = {name: agent(FakeModelProvider(TestModel())) for name, agent in AGENTS.items()}
    built["intent"] = IntentAgent(FakeModelProvider(TestModel()))
    tools = {name for a in built.values() for ts in a.agent.toolsets for name in ts.tools}
    lists = [policy.CARD, set(policy.INSTANT), policy.READ]
    assert tools <= set().union(*lists), f"unclassified: {tools - set().union(*lists)}"
    assert sum(len(names) for names in lists) == len(set().union(*lists)), "a tool in two lists"


class _Store:
    def __init__(self) -> None:
        self.drafts: list[str] = []

    async def create_draft(self, name: str) -> str:
        self.drafts.append(name)
        return name

    async def get_workflow(self, workflow_id: str) -> dict:
        return {"id": workflow_id}


@dataclass
class _Ports:
    workflow: Any = None


@dataclass
class _Deps:
    ports: _Ports


def _agent_with(tool_name: str, *, asks_first: bool) -> Agent:
    agent = Agent(
        TestModel(call_tools=[tool_name]),
        deps_type=_Deps,
        output_type=[str, DeferredToolRequests],
        capabilities=[ToolPolicy()],
    )

    async def tool(ctx: RunContext[_Deps]) -> str:
        if asks_first and not ctx.tool_call_approved:
            raise ApprovalRequired
        return await ctx.deps.ports.workflow.create_draft("Leads")

    agent.tool(tool, name=tool_name)
    return agent


async def test_a_read_tool_cannot_write():
    store = _Store()
    agent = _agent_with("get_workflow", asks_first=False)
    with pytest.raises(PermissionError, match="create_draft"):
        await agent.run("go", deps=_Deps(guarded(_Ports(workflow=store))))
    assert store.drafts == []


async def test_a_card_tool_writes_only_once_its_card_is_approved():
    store = _Store()
    deps = _Deps(guarded(_Ports(workflow=store)))

    careless = _agent_with("apply_workflow_operations", asks_first=False)
    with pytest.raises(PermissionError):
        await careless.run("go", deps=deps)
    assert store.drafts == [], "a CARD tool that forgot to ask still cannot save"

    agent = _agent_with("apply_workflow_operations", asks_first=True)
    proposed = await agent.run("go", deps=deps)
    call = proposed.output.approvals[0]
    await agent.run(
        message_history=proposed.all_messages(), deps=deps,
        deferred_tool_results=DeferredToolResults(approvals={call.tool_call_id: ToolApproved()}),
    )
    assert store.drafts == ["Leads"]


async def test_an_unlisted_tool_fails_loudly():
    agent = _agent_with("delete_everything", asks_first=False)
    with pytest.raises(RuntimeError, match="not in the tool policy"):
        await agent.run("go", deps=_Deps(guarded(_Ports(workflow=_Store()))))


async def test_reads_pass_through_and_code_outside_a_tool_may_write():
    store = _Store()
    ports = guarded(_Ports(workflow=store))
    assert await ports.workflow.get_workflow("wf_1") == {"id": "wf_1"}
    assert await ports.workflow.create_draft("After approval") == "After approval"
    assert guarded(_Ports()).workflow is None
