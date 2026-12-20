"""Orchestrator routing: `intent_type` is the key, dispatch is plain code.

(The regex fast-path this file used to cover is gone — typed answers arrive as
card responses and typed edits hit POST /workflows/operations directly. What
remains load-bearing: an authoring intent runs the authoring agent's leg, and a
leg that only answers text writes nothing.)
"""

from __future__ import annotations

from pydantic_ai.models.test import TestModel
from tests.fakes import FakeModelProvider, NullCapabilityPort

from repkate_backend.modules.conversation_service_v1.agents.workflow_author.agent import (  # noqa: E501
    WorkflowAuthoringAgent,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.orchestrator import (
    Orchestrator,
)
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims

BASE_DOC = {
    "schemaVersion": "workflow.v1",
    "workflowId": "email_to_slack",
    "version": "1.0",
    "name": "Email to Slack",
    "steps": [
        {"id": "st_read_email", "capabilityRef": "connector.gmail.list_messages", "input": {}},
    ],
}


class _RecordingPort:
    def __init__(self) -> None:
        self.created: list[dict] = []
        self.updated: list[dict] = []

    async def create_draft(self, *, account_id, user_id, name, config, template_id=None):
        self.created.append({"name": name, "config": config})

    async def update_config(self, *, account_id, workflow_id, config, status=None):
        self.updated.append({"workflow_id": workflow_id, "config": config})

    async def get_workflow(self, workflow_id, account_id, *, caller): return None
    async def get_template(self, template_id, account_id): return None
    async def list_workflows(self, account_id, **kw): return None
    async def validate_workflow(self, workflow_json): return []


def _context(port: _RecordingPort) -> AgentContext:
    return AgentContext(
        auth=AuthClaims(user_id="u1", account_id="a1"),
        conversation_id="s1",
        workflow_id="workflow_1",
        intent_type="workflow_authoring",
        user_message="add a teams step and rename the workflow",
        intent_summary={"intent": "workflow_authoring", "ready": True},
        workflow_json=BASE_DOC,
        ports=ToolPorts(capability=NullCapabilityPort(), workflow=port),
    )


async def test_authoring_intent_routes_to_the_authoring_agent() -> None:
    port = _RecordingPort()
    agent = WorkflowAuthoringAgent(
        FakeModelProvider(TestModel(call_tools=[], custom_output_text="On it."))
    )
    orchestrator = Orchestrator({"workflow_authoring": agent})

    events = [event async for event in orchestrator.run(_context(port), None)]

    assert len(events) > 0, "the authoring leg must have actually run"
    assert port.updated == [] and port.created == [], (
        "a text answer from the leg writes nothing — only an approved tool call saves"
    )


async def test_unknown_intent_type_runs_nothing() -> None:
    port = _RecordingPort()
    context = _context(port)
    context.intent_type = "something_new"
    orchestrator = Orchestrator({"workflow_authoring": object()})  # never touched

    events = [event async for event in orchestrator.run(context, None)]

    assert events == [] and port.updated == [] and port.created == []
