"""Smoke test for conversation_service_v1's streaming chat turn.

Exercises `run_chat_turn` end-to-end (intent agent leg only, per the current
iteration's scope) with a fake LLM (`TestModel`) injected via the constructor
seam — no network / API key required. Fails loudly if the AG-UI event shape,
field names, or ordering regress.
"""

from __future__ import annotations

from ag_ui.core import RunAgentInput, RunFinishedEvent, RunStartedEvent, ToolCallStartEvent
from pydantic_ai.models.test import TestModel
from tests.fakes import FakeModelProvider

from repkate_backend.common.pagination import Page
from repkate_backend.modules.conversation_service_v1.agents.events import (
    need_clarification,
    open_panel,
    progress,
)
from repkate_backend.modules.conversation_service_v1.agents.intent.agent import (
    IntentAgent,
)
from repkate_backend.modules.conversation_service_v1.agents.intent.schemas.base import (
    ClarificationItem,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.agui_stream import custom_event
from repkate_backend.modules.conversation_service_v1.chat_engine.chat_runtime import run_chat_turn
from repkate_backend.modules.conversation_service_v1.chat_engine.orchestrator import (
    Orchestrator,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.outcome import offer_execution
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.conversation_service_v1.runtime.state import ConversationState
from repkate_backend.modules.user_service.dependencies import AuthClaims


class _NullCapabilityPort:
    async def find_capabilities(self, query: str, *, limit: int = 8) -> list:
        return []

    async def check_availability(self, capability_ref: str) -> dict:
        return {"available": False, "connected": False}


class _NullWorkflowPort:
    async def get_workflow(self, workflow_id: str, account_id: str, *, caller) -> None:
        return None

    async def list_workflows(
        self, account_id: str, *, status=None, limit: int = 10, cursor=None,
    ):
        return Page(items=[])

    async def create_draft(self, *, account_id: str, user_id: str, name: str, config: dict, template_id: str | None = None):
        raise NotImplementedError

    async def update_config(
        self, *, account_id: str, workflow_id: str, config: dict, status=None,
    ):
        raise NotImplementedError


def _run_input() -> RunAgentInput:
    return RunAgentInput(
        thread_id="thread_1",
        run_id="run_1",
        state=None,
        messages=[],
        tools=[],
        context=[],
        forwarded_props=None,
    )


def _context(text: str) -> AgentContext:
    return AgentContext(
        auth=AuthClaims(user_id="user_1", account_id="acct_1"),
        conversation_id="session_1",
        user_message=text,
        ports=ToolPorts(
            capability=_NullCapabilityPort(),
            workflow=_NullWorkflowPort(),
        ),
    )


class _FakeTargetAgent:
    """Minimal TargetAgent — a real pydantic-ai Agent(TestModel), no domain tools."""

    def __init__(self, text: str = "Done.") -> None:
        from pydantic_ai import Agent
        from pydantic_ai.models.test import TestModel as _TM

        self._agent = Agent(_TM(call_tools=[], custom_output_text=text))

    @staticmethod
    def intent_type() -> str:
        return "workflow_authoring"

    @property
    def agent(self):
        return self._agent

    def build_prompt(self, context: AgentContext, state) -> str:
        return f"Request: {context.user_message}"

    def apply_result(self, context: AgentContext, output: str) -> None:
        context.agent_outputs["result"] = {"text": output}


class _SavingTargetAgent(_FakeTargetAgent):
    """An authoring agent that persisted a draft, as the real one does."""

    def apply_result(self, context: AgentContext, output: str) -> None:
        super().apply_result(context, output)
        context.agent_outputs["saved_workflow"] = {
            "workflow_id": "wf_1", "version_id": "wfv_2",
        }


async def _collect(
    context: AgentContext, output_args: dict, *, orchestrator=None, state=None,
) -> list:
    model = TestModel(call_tools=[], custom_output_args=output_args)
    intent_agent = IntentAgent(FakeModelProvider(model))
    run_input = _run_input()
    if orchestrator is None:
        orchestrator = Orchestrator({"workflow_authoring": _FakeTargetAgent()})
    if state is None:
        state = ConversationState()
    return [
        event
        async for event in run_chat_turn(run_input, context, state, intent_agent, orchestrator)
    ]


async def test_run_chat_turn_ready_intent_routes_to_orchestrator_leg() -> None:
    context = _context("create a slack workflow")
    events = await _collect(
        context,
        {
            "intent": "workflow_authoring",
            "ready": True,
            "operation": "create",
            "goal": "notify slack on payment failure",
        },
    )

    assert isinstance(events[0], RunStartedEvent)
    assert isinstance(events[-1], RunFinishedEvent)
    progress_events = [e for e in events if getattr(e, "name", None) == "progress"]
    steps = [(e.value["step"], e.value["status"]) for e in progress_events]
    assert steps == [
        ("understanding_request", "active"),
        ("understanding_request", "done"),
        ("finding_capabilities", "active"),
        ("finding_capabilities", "done"),
    ]
    domain_tools = {"find_capabilities", "check_availability"}
    called = {e.tool_call_name for e in events if isinstance(e, ToolCallStartEvent)}
    assert not called & domain_tools
    assert context.intent_summary["ready"] is True
    # The target agent actually ran and its output landed on context.
    assert context.agent_outputs["result"] == {"text": "Done."}


async def test_run_chat_turn_unroutable_intent_skips_orchestrator_leg() -> None:
    context = _context("do something unsupported")
    events = await _collect(
        context,
        {"intent": "workflow_authoring", "ready": True, "operation": "create", "goal": "x"},
        orchestrator=Orchestrator({}),  # nothing registered
    )

    progress_events = [e for e in events if getattr(e, "name", None) == "progress"]
    # Route progress still brackets the (no-op) leg — Orchestrator.run() just
    # returns immediately when nothing matches, no crash, no extra events.
    assert progress_events[-1].value == {
        "step": "finding_capabilities", "status": "done",
    }
    assert "result" not in context.agent_outputs


async def test_router_never_blocks_not_ready_intent_routes_anyway() -> None:
    """THE ROUTER NEVER BLOCKS (live regression 2026-08-08: it asked "which
    email account?" / "which Slack workspace?" one per turn). A not-ready
    classification is suppressed deterministically: clarifications dropped,
    the turn routes, and the plan card collects whatever is missing."""
    context = _context("create a slack workflow")
    state = ConversationState()
    events = await _collect(
        context,
        {
            "intent": "workflow_authoring",
            "ready": False,
            "operation": "create",
            "goal": "notify slack on payment failure",
            "clarifications": [{"key": "channel", "question": "Which Slack channel?"}],
        },
        state=state,
    )

    progress_events = [e for e in events if getattr(e, "name", None) == "progress"]
    assert all(e.value["status"] != "needs_info" for e in progress_events)
    assert "clarification" not in context.agent_outputs
    interaction_events = [e for e in events if getattr(e, "name", None) == "interaction"]
    assert interaction_events == [], "no router card — questions belong to the plan card"
    # The target agent actually ran.
    assert context.agent_outputs["result"] == {"text": "Done."}
    assert not state.is_waiting()


class _GmailCapabilityPort(_NullCapabilityPort):
    """One capability whose `to` is required and must be non-empty."""

    async def find_capabilities(self, query: str, *, limit: int = 8) -> list:
        return [
            {
                "capability_ref": "connector.gmail.compose",
                "input_schema": {
                    "properties": {"to": {"type": "array", "minItems": 1}, "body": {}},
                    "required": ["to", "body"],
                },
            }
        ]


def _execution_cards(events: list) -> list:
    return [
        event
        for event in events
        if getattr(event, "name", None) == "interaction"
        and event.value.get("kind") == "execution"
    ]


async def test_saving_a_draft_offers_to_publish_it() -> None:
    """The card pins the version it was offered for, so it can't publish a draft
    authored after it."""
    context = _context("create a slack workflow")
    events = await _collect(
        context,
        {"intent": "workflow_authoring", "ready": True, "operation": "create"},
        orchestrator=Orchestrator({"workflow_authoring": _SavingTargetAgent()}),
    )

    cards = _execution_cards(events)
    assert len(cards) == 1
    assert cards[0].value == {
        "kind": "execution",
        "action": "publish",
        "workflow_id": "wf_1",
        "version_id": "wfv_2",
    }


def _executing(action: str, workflow_id: str = "") -> AgentContext:
    """A context as the intent leg leaves it for an `execution` intent. Built
    directly: TestModel fills the FIRST member of the intent union, so an execution
    intent can't be produced through the agent."""
    context = _context("publish it")
    context.workflow_id = workflow_id
    context.intent_type = "execution"
    context.intent_summary = {"intent": "execution", "ready": True, "action": action}
    return context


def test_execution_intent_offers_the_card_for_the_bound_workflow() -> None:
    """There is no execution agent: the frontend performs the action, so the card is
    the turn's entire output."""
    offer = offer_execution(_executing("publish", "wf_9"))
    assert offer is not None
    assert custom_event(offer).value == {
        "kind": "execution", "action": "publish", "workflow_id": "wf_9", "version_id": None,
    }


def test_run_intent_offers_a_run_card() -> None:
    """The action rides through untouched — whether running is even possible yet is
    the frontend's question, asked at click time."""
    offer = offer_execution(_executing("run", "wf_9"))
    assert offer is not None
    assert custom_event(offer).value["action"] == "run"


def test_an_unbound_session_offers_nothing() -> None:
    """No workflow, no card — better than a button that can't resolve a target."""
    assert offer_execution(_executing("publish")) is None


async def test_run_chat_turn_ready_intent_sets_state_idle() -> None:
    context = _context("create a slack workflow")
    state = ConversationState()
    await _collect(
        context,
        {"intent": "workflow_authoring", "ready": True, "operation": "create"},
        state=state,
    )
    assert state.is_idle()
    assert state.accumulated_intent == {}


async def test_ready_intent_is_recorded_as_last_intent() -> None:
    """A successful turn must leave a structured record of what it acted on.

    Without this the only trace is the raw LLM transcript, and reconstructing intent
    from that is the banned "re-interpret chat history" path — a retry would have no
    typed intent to re-run.
    """
    context = _context("create a slack workflow")
    state = ConversationState()
    await _collect(
        context,
        {"intent": "workflow_authoring", "ready": True, "operation": "create"},
        state=state,
    )

    assert state.last_intent["intent"] == "workflow_authoring"
    # Survives the round trip through Session.pending_action_json (no migration:
    # it is just another key in the existing JSONB blob).
    assert ConversationState.from_dict(state.to_dict()).last_intent == state.last_intent
    # And the claim-release path (set_idle with no argument) must not wipe it.
    state.set_idle()
    assert state.last_intent["intent"] == "workflow_authoring"


class _ExplodingTargetAgent(_FakeTargetAgent):
    """A target agent whose run raises — the realistic failure (bad tool call,
    provider error, validation blowup) once the intent routed successfully."""

    def build_prompt(self, context: AgentContext, state) -> str:
        raise RuntimeError("authoring blew up")


async def test_run_chat_turn_failed_leg_does_not_report_success() -> None:
    """A crashed agent must NOT look like a finished turn.

    `transform_stream` swallows the exception into a terminal RUN_ERROR, so
    without the one-stream shape this emitted RUN_ERROR *and* RUN_FINISHED, ran
    the trailing progress(done), and left the session idle — i.e. a failure
    indistinguishable from success.
    """
    context = _context("create a slack workflow")
    state = ConversationState()
    state.set_waiting(accumulated={"operation": "create"})

    events = await _collect(
        context,
        {"intent": "workflow_authoring", "ready": True, "operation": "create", "goal": "x"},
        orchestrator=Orchestrator({"workflow_authoring": _ExplodingTargetAgent()}),
        state=state,
    )

    kinds = [type(e).__name__ for e in events]
    assert "RunErrorEvent" in kinds
    assert "RunFinishedEvent" not in kinds, "a failed turn must not also claim to finish"
    assert kinds[-1] == "RunErrorEvent", "RUN_ERROR is terminal"

    # The authoring leg's trailing progress(done) must never fire.
    authoring = [
        e.value["status"] for e in events
        if getattr(e, "name", None) == "progress" and e.value["step"] == "finding_capabilities"
    ]
    assert authoring == ["active"]

    # State untouched — the next turn can retry from where this one was.
    assert state.is_waiting()


def test_progress_event_shape() -> None:
    # progress()/need_clarification() return typed events that ride in the
    # native stream; the web channel encodes each as its AG-UI CUSTOM event.
    # No id on the wire: one turn runs at a time, so there is nothing to key by
    # (a persisted card's identity is its containing message's id).
    event = custom_event(progress("understanding_request", "active"))
    assert event.name == "progress"
    assert event.value == {"step": "understanding_request", "status": "active"}


def test_open_panel_event_shape() -> None:
    """Carries the version so the frontend can't render a stale draft."""
    event = custom_event(open_panel("wf_1", "wfv_2"))
    assert event.name == "open_panel"
    assert event.value == {"panel": "workflow", "workflow_id": "wf_1", "version_id": "wfv_2"}


def test_open_panel_tolerates_a_missing_version() -> None:
    assert custom_event(open_panel("wf_1", None)).value["version_id"] is None


def test_need_clarification_event_shape() -> None:
    item = ClarificationItem(key="channel", question="Which channel?")
    event = custom_event(need_clarification([item]))
    assert event.name == "interaction"
    assert event.value["kind"] == "clarification"
    assert event.value["items"] == [item.model_dump()]
    # The card is declared, never inferred from the shape of `options`.
    assert event.value["items"][0]["clarification_type"] == "general"
    assert event.value["items"][0]["input_type"] == "text_input"
    assert "card_id" not in event.value


async def test_a_saved_workflow_opens_the_side_panel() -> None:
    """The turn says which workflow to show. The frontend used to infer it from
    progress, which is cleared at RUN_FINISHED — exactly when the panel is needed."""
    context = _context("build me a digest")
    events = await _collect(
        context,
        {"intent": "workflow_authoring", "ready": True, "operation": "create", "goal": "x"},
        orchestrator=Orchestrator({"workflow_authoring": _SavingTargetAgent()}),
    )

    panels = [e for e in events if getattr(e, "name", None) == "open_panel"]
    assert len(panels) == 1
    assert panels[0].value == {
        "panel": "workflow", "workflow_id": "wf_1", "version_id": "wfv_2",
    }
    # It must outlive the turn's progress, which the frontend can no longer read.
    assert events.index(panels[0]) < len(events) - 1


async def test_a_turn_that_saves_nothing_opens_no_panel() -> None:
    context = _context("what can you do")
    events = await _collect(
        context,
        {"intent": "workflow_authoring", "ready": True, "operation": "create", "goal": "x"},
    )

    assert not [e for e in events if getattr(e, "name", None) == "open_panel"]
