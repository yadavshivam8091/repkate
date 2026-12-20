"""Template setup through the plan card — deterministic on BOTH turns.

Picking a template must never call a model: the propose turn dry-runs the
instantiation and emits a plan_approval card whose fields are the template's
declared inputs; the approve turn applies the (edited) operations for real and
binds the session. A model anywhere in either turn is a regression — the
scripted intent model raises if it is ever invoked.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from ag_ui.core import RunAgentInput
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, FunctionModel
from tests.fakes import FakeCatalog, FakeModelProvider, NullCapabilityPort

from repkate_backend.modules.conversation_service_v1.agents.intent.agent import (
    IntentAgent,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.chat_runtime import ChatRuntime
from repkate_backend.modules.conversation_service_v1.chat_engine.orchestrator import (
    Orchestrator,
)
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.conversation_service_v1.runtime.state import (
    ClaimedTurn,
    ConversationState,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims

TEMPLATE_DOC = {
    "schemaVersion": "workflow.v1",
    "workflowId": "gst_collector",
    "version": "1.0",
    "name": "GST Document Collector",
    "inputs": [
        {"name": "sheet_url", "type": "string", "required": True,
         "label": "Sheet URL", "description": "Where should collected invoices be listed?"},
        {"name": "reminder_day", "type": "string", "required": False, "default": "monday"},
    ],
    "triggers": [
        {"id": "tr_monthly", "name": "Monthly on the 5th",
         "capabilityRef": "logic.schedule.cron", "input": {"cron": "0 9 5 * *"}},
    ],
    "steps": [
        {"id": "st_collect", "name": "Collect invoices",
         "capabilityRef": "connector.gmail.list_messages", "input": {"query": "invoice"}},
    ],
}


class _TemplatePort:
    """Workflow port: serves the template, records the one write."""

    def __init__(self) -> None:
        self.created: list[dict] = []

    async def get_template(self, template_id: str, account_id: str) -> dict | None:
        return {"workflowJson": TEMPLATE_DOC} if template_id == "tpl_gst" else None

    async def create_draft(self, *, account_id, user_id, name, config, template_id=None):
        self.created.append({"name": name, "config": config})
        return SimpleNamespace(id="workflow_new", name=name, draft_version_id="v1")

    async def get_workflow(self, workflow_id, account_id, *, caller):
        return None


def _never_called_model() -> FunctionModel:
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        raise AssertionError("template setup must not invoke a model")

    return FunctionModel(respond)


class _StubService:
    def __init__(self, state: ConversationState, port: _TemplatePort) -> None:
        self._state = state
        self._port = port
        self.completed: list[dict] = []
        self.context: AgentContext | None = None

    async def get_session(self, user_id, account_id, session_id):
        return SimpleNamespace(id=session_id, scope="workflow")

    async def claim_turn(self, session_id, current_user, text, metadata=None):
        context = AgentContext(
            auth=current_user,
            conversation_id=session_id,
            message_id="message_tpl_1",
            user_message=text,
            metadata=metadata or {},
            ports=ToolPorts(
                capability=NullCapabilityPort(), workflow=self._port, catalog=FakeCatalog(),
            ),
        )
        self.context = context
        return ClaimedTurn(action="granted", state=self._state), context

    async def complete_turn_from_context(self, session_id, context, state, *, error=None):
        self.completed.append({"state": state, "error": error, "status": state.status})
        return "message_done"


def _run_input(forwarded_props=None) -> RunAgentInput:
    return RunAgentInput(
        thread_id="t1", run_id="r1", state=None,
        messages=[], tools=[], context=[], forwarded_props=forwarded_props,
    )


def _runtime(service: _StubService) -> ChatRuntime:
    return ChatRuntime(service, IntentAgent(FakeModelProvider(_never_called_model())), Orchestrator({}))


async def _events(runtime: ChatRuntime, forwarded_props: dict) -> list[Any]:
    return [
        e async for e in runtime.handle_chat(
            "session_1",
            AuthClaims(user_id="u1", account_id="a1"),
            "Set up the GST template",
            _run_input(forwarded_props),
            scope="workflow",
        )
    ]


def _interactions(events: list[Any]) -> list[dict]:
    return [e.value for e in events if getattr(e, "name", None) == "interaction"]


async def test_template_pick_emits_the_plan_card_without_a_model() -> None:
    state = ConversationState()
    state.set_running()
    port = _TemplatePort()
    service = _StubService(state, port)

    events = await _events(_runtime(service), {"template_setup": "tpl_gst"})

    assert port.created == [], "nothing is written before approval"
    cards = _interactions(events)
    assert len(cards) == 1 and cards[0]["kind"] == "plan_approval"
    # The whole template, one op per part: the wizard renders a section for the
    # trigger and each step (editable in place), then Setup for declared inputs.
    assert [(op["op"], op.get("step_id") or op.get("capability_ref") or op.get("name"))
            for op in cards[0]["operations"]] == [
        ("add_trigger", "logic.schedule.cron"),
        ("replace_step", "st_collect"),
        ("set_workflow_input", "sheet_url"),
        ("set_workflow_input", "reminder_day"),
    ]
    ops = {op["op"]: op for op in cards[0]["operations"]}
    assert ops["add_trigger"]["input"] == {"cron": "0 9 5 * *"}
    assert ops["add_trigger"]["replace_existing"] is True
    assert ops["replace_step"]["capability_ref"] == "connector.gmail.list_messages"
    assert ops["replace_step"]["input"] == {"query": "invoice"}
    # Only the input without a value becomes a question, worded from its spec.
    assert [m["key"] for m in cards[0]["missing"]] == ["inputs.sheet_url"]
    assert cards[0]["missing"][0]["question"].startswith("Where should")
    # The pause: waiting on the card, with the template pinned for the resume.
    assert state.is_waiting()
    plan = state.accumulated_intent["pending_plan"]
    assert plan["template_id"] == "tpl_gst"
    assert plan["tool_call_id"] == cards[0]["tool_call_id"]


async def test_unknown_template_answers_honestly_and_pauses_nothing() -> None:
    state = ConversationState()
    state.set_running()
    service = _StubService(state, _TemplatePort())

    events = await _events(_runtime(service), {"template_setup": "tpl_missing"})

    assert _interactions(events) == []
    said = "".join(
        e.delta for e in events if type(e).__name__ == "TextMessageContentEvent"
    )
    assert "couldn't open that template" in said
    assert not state.is_waiting()


def _pending_state() -> ConversationState:
    state = ConversationState()
    state.set_waiting(accumulated={"pending_plan": {
        "tool_call_id": "tpl_call_1",
        "template_id": "tpl_gst",
        "operations": [{"op": "set_workflow_input", "name": "sheet_url", "value": None}],
        "user_message": "Set up the GST template",
    }})
    state.set_running()
    return state


async def test_approve_applies_once_and_binds_the_session() -> None:
    state = _pending_state()
    port = _TemplatePort()
    service = _StubService(state, port)

    events = await _events(_runtime(service), {"card_response": {
        "tool_call_id": "tpl_call_1",
        "approved": True,
        # The frontend folds card edits into the FULL batch and sends it back.
        "operations": [
            {"op": "add_trigger", "capability_ref": "logic.schedule.cron",
             "input": {"cron": "0 9 1 * *"}, "replace_existing": True},
            {"op": "replace_step", "step_id": "st_collect",
             "capability_ref": "connector.gmail.list_messages",
             "input": {"query": "invoice OR bill"}},
            {"op": "set_workflow_input", "name": "sheet_url", "value": "https://sheet"},
        ],
    }})

    # The one write happened, with the card's EDITED values in the document.
    assert len(port.created) == 1
    doc = port.created[0]["config"]["workflowJson"]
    assert {i["name"]: i.get("default") for i in doc["inputs"]}["sheet_url"] == "https://sheet"
    # The edited trigger REPLACED the template's, never stacked beside it.
    assert [t["input"]["cron"] for t in doc["triggers"]] == ["0 9 1 * *"]
    # The step was edited in place — same id, same position.
    assert [(s["id"], s["input"]["query"]) for s in doc["steps"]] == [
        ("st_collect", "invoice OR bill"),
    ]
    context = service.context
    assert context is not None and context.workflow_id == "workflow_new"
    assert context.agent_outputs["saved_workflow"]["workflow_id"] == "workflow_new"
    assert context.agent_outputs["plan_resolution"]["status"] == "answered"
    # The turn tells the frontend to show the new draft and offers publishing it.
    assert [e.value["panel"] for e in events if getattr(e, "name", None) == "open_panel"]
    offers = [v for v in _interactions(events) if v["kind"] == "execution"]
    assert offers and offers[0]["workflow_id"] == "workflow_new"
    assert not state.is_waiting()


async def test_deny_writes_nothing_and_clears_the_pause() -> None:
    state = _pending_state()
    port = _TemplatePort()
    service = _StubService(state, port)

    await _events(_runtime(service), {"card_response": {
        "tool_call_id": "tpl_call_1", "approved": False,
    }})

    assert port.created == []
    context = service.context
    assert context is not None
    assert context.agent_outputs["plan_resolution"]["status"] == "declined"
    assert "saved_workflow" not in context.agent_outputs
    assert not state.is_waiting()
