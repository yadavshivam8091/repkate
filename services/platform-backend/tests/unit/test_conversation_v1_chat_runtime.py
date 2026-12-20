"""ChatRuntime: the claim / release contract around a turn.

The concurrency guard itself (SELECT ... FOR UPDATE in
`ConversationRepository.claim_chat_turn`) needs a real DB; what's covered here is
the runtime's half — refuse to run when the claim is denied, and ALWAYS release the
claim afterwards so a crash or a disconnect can't wedge the session in RUNNING.
"""

from __future__ import annotations

from types import SimpleNamespace

import anyio
import pytest
from ag_ui.core import RunAgentInput
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel
from tests.fakes import FakeModelProvider, NullCapabilityPort

from repkate_backend.modules.conversation_service_v1.agents.events import TURN_FAILED_MESSAGE
from repkate_backend.modules.conversation_service_v1.agents.intent.agent import (
    IntentAgent,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.chat_runtime import ChatRuntime
from repkate_backend.modules.conversation_service_v1.chat_engine.orchestrator import (
    Orchestrator,
)
from repkate_backend.modules.conversation_service_v1.exceptions import TurnAlreadyRunningError
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.conversation_service_v1.runtime.state import (
    ClaimedTurn,
    ConversationState,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims


class _StubService:
    """Stands in for ConversationService: hands back a canned claim and records
    exactly what the runtime persisted at the end of the turn."""

    def __init__(self, claim: ClaimedTurn) -> None:
        self._claim = claim
        self.completed: list[dict] = []

    async def get_session(self, user_id, account_id, session_id):
        return SimpleNamespace(id=session_id, scope="workflow")

    async def claim_turn(self, session_id, current_user, text, metadata=None):
        self.claimed_metadata = metadata
        if not self._claim.granted:
            return self._claim, None
        context = AgentContext(
            auth=current_user,
            conversation_id=session_id,
            user_message=text,
            metadata=metadata or {},
            ports=ToolPorts(
                capability=NullCapabilityPort(), workflow=NullCapabilityPort(),
            ),
        )
        return self._claim, context

    async def complete_turn_from_context(self, session_id, context, state, *, error=None):
        self.completed.append({"state": state, "error": error, "status": state.status})
        return "message_1"


def _run_input(forwarded_props=None) -> RunAgentInput:
    return RunAgentInput(
        thread_id="thread_1", run_id="run_1", state=None,
        messages=[], tools=[], context=[], forwarded_props=forwarded_props,
    )


def _says(text: str) -> FunctionModel:
    """A model that answers in plain text — the chit-chat branch of the intent
    agent's `[IntentSchema, str]` output. TestModel can't do this: it refuses
    `custom_output_text` whenever output tools exist."""

    async def stream(messages, info):
        yield text

    return FunctionModel(stream_function=stream)


def _runtime(
    service: _StubService,
    *,
    target=None,
    intent_args: dict | None = None,
    intent_seed: int = 0,
    model=None,
) -> ChatRuntime:
    # TestModel picks the output tool by position in the IntentSchema union
    # (WorkflowAuthoringIntent, ExecutionIntent, InformationIntent) — `intent_seed`
    # must match whichever schema `intent_args` fills in.
    model = model or TestModel(
        call_tools=[],
        custom_output_args=intent_args or {
            "intent": "workflow_authoring", "ready": True, "operation": "create", "goal": "x",
        },
        seed=intent_seed,
    )
    agents = {"workflow_authoring": target} if target is not None else {}
    return ChatRuntime(service, IntentAgent(FakeModelProvider(model)), Orchestrator(agents))


class _OkTarget:
    @staticmethod
    def intent_type() -> str:
        return "workflow_authoring"

    def __init__(self) -> None:
        from pydantic_ai import Agent
        self._agent = Agent(TestModel(call_tools=[], custom_output_text="done"))

    @property
    def agent(self):
        return self._agent

    def build_prompt(self, context, state) -> str:
        return "go"

    def apply_result(self, context, output) -> None:
        context.agent_outputs["result"] = {"text": output}


class _ExplodingTarget(_OkTarget):
    def build_prompt(self, context, state) -> str:
        raise RuntimeError("authoring blew up")


async def test_busy_session_refuses_the_turn() -> None:
    """A second message while a turn runs must not start a racing turn."""
    service = _StubService(ClaimedTurn(action="busy"))
    runtime = _runtime(service)

    with pytest.raises(TurnAlreadyRunningError) as exc:
        async for _ in runtime.handle_chat(
            "session_1", AuthClaims(user_id="u", account_id="a"), "hi", _run_input(),
            scope="workflow",
        ):
            pass

    # User-facing text, not jargon — this reaches the UI as a 409 body.
    assert "still working" in str(exc.value).lower()
    # Nothing was persisted: no turn ran.
    assert service.completed == []


async def test_suggestion_metadata_reaches_the_turn_context() -> None:
    """A tapped chip's metadata rides `forwarded_props` onto the context, so the
    next turn already knows what the chip carried and can't re-ask for it."""
    state = ConversationState()
    state.set_running()
    service = _StubService(ClaimedTurn(action="granted", state=state))
    runtime = _runtime(service, target=_OkTarget())

    async for _ in runtime.handle_chat(
        "session_1",
        AuthClaims(user_id="u", account_id="a"),
        "Show me Invoice Digest",
        _run_input({"workflow_id": "wf_1"}),
        scope="workflow",
    ):
        pass

    assert service.claimed_metadata == {"workflow_id": "wf_1"}


async def test_chit_chat_replies_in_text_and_routes_nowhere() -> None:
    """A greeting comes back as GeneralMessageIntent. Its `reply` IS the whole
    turn: it must stream to the user, be recorded as the turn's result (the only
    thing persisted), emit chips, run NO target agent, and leave the session idle —
    not waiting on a clarification that was never asked."""
    state = ConversationState()
    state.set_running()
    service = _StubService(ClaimedTurn(action="granted", state=state))
    # No target agents registered at all: routing anywhere would raise.
    runtime = _runtime(
        service,
        intent_args={
            "intent": "general_message",
            "reply": "Hi, I'm Lavanya — what shall we build?",
        },
        intent_seed=3,
    )

    events = [
        e async for e in runtime.handle_chat(
            "session_1", AuthClaims(user_id="u", account_id="a"), "hi", _run_input(),
            scope="workflow",
        )
    ]

    assert [type(e).__name__ for e in events][-1] == "RunFinishedEvent"
    # The greeting reached the user as a normal assistant message.
    said = "".join(
        e.delta for e in events if type(e).__name__ == "TextMessageContentEvent"
    )
    assert said.startswith("Hi, I'm Lavanya")
    # No suggestion chips: the frontend's welcome block (starters + templates)
    # owns the somewhere-to-go job pre-workflow.
    chips = [e for e in events if getattr(e, "name", None) == "suggestions"]
    assert chips == []
    # Idle, not waiting — nothing was asked, so nothing is pending.
    assert service.completed[0]["status"] != "waiting_for_user"


async def test_successful_turn_releases_the_claim() -> None:
    state = ConversationState()
    state.set_running()
    service = _StubService(ClaimedTurn(action="granted", state=state))
    runtime = _runtime(service, target=_OkTarget())

    events = [
        e async for e in runtime.handle_chat(
            "session_1", AuthClaims(user_id="u", account_id="a"), "hi", _run_input(),
            scope="workflow",
        )
    ]

    assert [type(e).__name__ for e in events][-1] == "RunFinishedEvent"
    assert len(service.completed) == 1
    assert service.completed[0]["error"] is None
    # Released — a session left RUNNING would reject every later message.
    assert service.completed[0]["status"] != "running"


async def test_failed_turn_still_releases_the_claim_and_records_the_error() -> None:
    state = ConversationState()
    state.set_running()
    service = _StubService(ClaimedTurn(action="granted", state=state))
    runtime = _runtime(service, target=_ExplodingTarget())

    events = [
        e async for e in runtime.handle_chat(
            "session_1", AuthClaims(user_id="u", account_id="a"), "hi", _run_input(),
            scope="workflow",
        )
    ]

    kinds = [type(e).__name__ for e in events]
    assert kinds[-1] == "RunErrorEvent"
    assert "RunFinishedEvent" not in kinds
    assert len(service.completed) == 1
    # The raw exception ("authoring blew up") must never reach the persisted
    # message or the wire — only the generic message, same as RunErrorEvent.
    assert service.completed[0]["error"] == TURN_FAILED_MESSAGE
    assert "authoring blew up" not in service.completed[0]["error"]
    assert service.completed[0]["status"] != "running"


async def test_disconnect_mid_stream_still_releases_the_claim() -> None:
    """Client closes the tab: the generator is closed part-way, and the release
    must still run — otherwise the session stays claimed forever."""
    state = ConversationState()
    state.set_running()
    service = _StubService(ClaimedTurn(action="granted", state=state))
    runtime = _runtime(service, target=_OkTarget())

    events = runtime.handle_chat(
        "session_1", AuthClaims(user_id="u", account_id="a"), "hi", _run_input(),
            scope="workflow",
    )
    assert type(await anext(events)).__name__ == "RunStartedEvent"
    await events.aclose()  # what Starlette does when the client goes away

    assert len(service.completed) == 1, "release must run on disconnect"
    assert service.completed[0]["status"] != "running"


async def test_a_turn_cut_off_while_a_card_waits_leaves_the_card_answerable() -> None:
    """An interjection that dies (tab closed, agent failed) must not take the
    pending plan card with it — the card is still on screen, so Approve must
    still resume it."""
    card = {"tool_call_id": "call_1", "operations": []}
    state = ConversationState()
    state.wait_on_card(card)
    state.set_running()
    service = _StubService(ClaimedTurn(action="granted", state=state))
    runtime = _runtime(service, target=_ExplodingTarget())

    events = [
        e async for e in runtime.handle_chat(
            "session_1", AuthClaims(user_id="u", account_id="a"), "what does it do?",
            _run_input(), scope="workflow",
        )
    ]

    assert [type(e).__name__ for e in events][-1] == "RunErrorEvent"
    released = service.completed[0]["state"]
    assert released.is_waiting()
    assert released.pending_card() == card


class _SavesThenFails(_OkTarget):
    """Saves, then its model goes away before it can say so."""

    def __init__(self) -> None:
        from pydantic_ai import Agent
        from pydantic_ai.models.function import DeltaToolCall

        calls: list[int] = []

        async def stream(messages, info):
            calls.append(1)
            if len(calls) > 1:
                raise RuntimeError("the model went away after the save")
            yield {0: DeltaToolCall(name="save", json_args="{}", tool_call_id="call_save")}

        self._agent = Agent(FunctionModel(stream_function=stream))

        @self._agent.tool
        async def save(ctx) -> str:
            ctx.deps.agent_outputs["saved_workflow"] = {"workflow_id": "wf_1", "name": "Leads"}
            return "saved"


async def test_a_card_whose_save_happened_is_not_left_to_apply_again() -> None:
    """The retry key is the card: once its save happened, a turn that then fails
    must not leave it waiting, or Retry would save a second copy."""
    state = ConversationState()
    state.wait_on_card({"tool_call_id": "call_1", "operations": []})
    state.set_running()
    service = _StubService(ClaimedTurn(action="granted", state=state))
    runtime = _runtime(service, target=_SavesThenFails())

    events = [
        e async for e in runtime.handle_chat(
            "session_1", AuthClaims(user_id="u", account_id="a"), "approve", _run_input(),
            scope="workflow",
        )
    ]

    assert [type(e).__name__ for e in events][-1] == "RunErrorEvent"
    released = service.completed[0]["state"]
    assert released.pending_card() is None and released.is_idle()


async def test_the_build_plan_is_saved_even_when_the_turn_fails() -> None:
    """Its statuses record real saves (part 1 is in the app), so whatever plan
    the chat holds when a turn fails is saved with the state, not rolled back."""
    plan = {"app": "A", "items": [{"name": "Part 1", "status": "built"}]}

    class _PlanService(_StubService):
        async def claim_turn(self, session_id, current_user, text, metadata=None):
            claim, context = await super().claim_turn(session_id, current_user, text, metadata)
            context.plan = plan
            return claim, context

    state = ConversationState()
    state.set_running()
    service = _PlanService(ClaimedTurn(action="granted", state=state))
    runtime = _runtime(service, target=_ExplodingTarget())

    events = [
        e async for e in runtime.handle_chat(
            "session_1", AuthClaims(user_id="u", account_id="a"), "hi", _run_input(),
            scope="workflow",
        )
    ]

    assert [type(e).__name__ for e in events][-1] == "RunErrorEvent"
    assert service.completed[0]["state"].plan == plan


async def test_a_session_posted_to_the_other_scopes_route_is_not_found() -> None:
    """The routes are separate on purpose: an app conversation never runs on the
    workflow route's rules. It is a 404 before anything is claimed or persisted."""
    from repkate_backend.modules.conversation_service_v1.exceptions import SessionNotFoundError

    service = _StubService(ClaimedTurn(action="granted", state=ConversationState()))
    runtime = _runtime(service)

    with pytest.raises(SessionNotFoundError):
        async for _ in runtime.handle_chat(
            "session_1", AuthClaims(user_id="u", account_id="a"), "hi", _run_input(),
            scope="app",
        ):
            pass
    assert service.completed == [], "nothing was claimed, so nothing was persisted"


class _SlowReleaseService(_StubService):
    """The real release awaits the database; the stub has to await too, or a
    cancelled task never hits a checkpoint and the bug can't show."""

    async def complete_turn_from_context(self, session_id, context, state, *, error=None):
        await anyio.sleep(0)
        return await super().complete_turn_from_context(
            session_id, context, state, error=error,
        )


async def test_disconnect_under_cancellation_still_releases_the_claim() -> None:
    """What Starlette actually does on disconnect (ASGI < 2.4): it cancels the
    response task, then the generator closes inside that cancelled scope. The
    release in `finally` must survive the cancellation, not just a plain aclose()."""
    state = ConversationState()
    state.set_running()
    service = _SlowReleaseService(ClaimedTurn(action="granted", state=state))
    runtime = _runtime(service, target=_OkTarget())

    events = runtime.handle_chat(
        "session_1", AuthClaims(user_id="u", account_id="a"), "hi", _run_input(),
        scope="workflow",
    )
    assert type(await anext(events)).__name__ == "RunStartedEvent"
    with anyio.CancelScope() as scope:
        scope.cancel()
        await events.aclose()

    assert len(service.completed) == 1, "release must survive a cancelled disconnect"
    assert service.completed[0]["status"] != "running"
