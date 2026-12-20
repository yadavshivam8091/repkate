"""The app author on its own: its build plan, asking before each part, and a
whole build run with no intent agent and no chat state — only its input, its
output and fake ports."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from tests.fakes import FakeModelProvider

import repkate_backend.modules.conversation_service_v1.agents.leg as legs
from repkate_backend.modules.conversation_service_v1.agents.app_author import (
    AppAuthor,
    AppAuthoringAgent,
    AppAuthorInput,
    AppAuthorOutput,
    AppAuthorPorts,
    CardAnswer,
    PieceResult,
)
from repkate_backend.modules.conversation_service_v1.agents.app_author import plan as todo
from repkate_backend.modules.conversation_service_v1.agents.app_author.agent import (
    _app_state_receipt,
)
from repkate_backend.modules.conversation_service_v1.agents.app_author.build import (
    build_next_part,
)
from repkate_backend.modules.conversation_service_v1.agents.app_author.deps import AppAuthorDeps
from repkate_backend.modules.conversation_service_v1.agents.events import Card
from repkate_backend.modules.conversation_service_v1.runtime.state import ConversationState
from repkate_backend.modules.user_service.dependencies import AuthClaims

AUTH = AuthClaims(user_id="u1", account_id="a1")
APP = {"id": "app_1", "name": "Complaints", "description": "", "status": "draft"}
PARTS = [
    {"name": "Complaint list", "kind": "workflow", "does": "Keeps every complaint",
     "uses": ["WhatsApp", "Airtable"], "section": True, "entity": "Complaint",
     "arrives": "WhatsApp", "keeps": "Airtable"},
    {"name": "Daily summary", "kind": "workflow", "does": "Emails open complaints at 9",
     "uses": ["Gmail"], "section": False},
]


class _Author:
    """The app author's own agent, as the build loop drives it."""

    agent = SimpleNamespace(name="stub")

    def build_prompt(self, context, state):
        return "x"

    def apply_result(self, context, output):
        pass


def _deps(**overrides: Any) -> AppAuthorDeps:
    values: dict[str, Any] = {
        "auth": AUTH, "app_id": "app_1", "app_summary": dict(APP),
        "plan": todo.new_plan("Complaints", PARTS),
    }
    values.update(overrides)
    return AppAuthorDeps(**values)


def _proposing_leg(briefs: list[str]):
    """A part build that always ends on its card."""

    async def leg(target, context, state, *, carries_history=False, resume=None):
        briefs.append(context.prompt_override)
        context.agent_outputs["pending_approval"] = [
            {"tool_call_id": "c1", "tool_name": "apply_workflow_operations",
             "args": {"operations": []}},
        ]
        if False:
            yield None

    return leg


async def _drive(events: AsyncIterator[Any]) -> list[Any]:
    return [event async for event in events]


async def _run(author: AppAuthor, input: AppAuthorInput, ports: AppAuthorPorts):
    events: list[Any] = []
    output: AppAuthorOutput | None = None
    async for item in author.run(input, ports, auth=AUTH):
        if isinstance(item, AppAuthorOutput):
            output = item
        else:
            events.append(item)
    assert output is not None
    return events, output


# ── Asking before each part ──


async def test_with_asking_on_the_next_part_is_offered_not_built(monkeypatch):
    briefs: list[str] = []
    monkeypatch.setattr(legs, "stream_agent_leg", _proposing_leg(briefs))
    deps = _deps(confirm_next_part=True)
    todo.mark(deps.plan, "Complaint list", todo.BUILT)

    await _drive(build_next_part(deps, _Author(), go_ahead=False))

    assert briefs == [], "nothing is built before the person agrees"
    preview = deps.agent_outputs["pending_preview"]
    assert preview["target"] == {"kind": "part", "id": None}
    assert preview["changes"][0]["name"] == "Daily summary"
    assert preview["changes"][0]["does"] == "Emails open complaints at 9"
    assert preview["changes"][0]["uses"] == ["Gmail"]


async def test_with_asking_off_the_next_part_is_built_at_once(monkeypatch):
    briefs: list[str] = []
    monkeypatch.setattr(legs, "stream_agent_leg", _proposing_leg(briefs))
    deps = _deps(confirm_next_part=False)
    todo.mark(deps.plan, "Complaint list", todo.BUILT)

    await _drive(build_next_part(deps, _Author(), go_ahead=False))

    assert len(briefs) == 1 and "Build the part 'Daily summary'" in briefs[0]
    assert "pending_next_part" not in deps.agent_outputs


async def test_a_go_ahead_builds_the_next_part_without_asking(monkeypatch):
    briefs: list[str] = []
    monkeypatch.setattr(legs, "stream_agent_leg", _proposing_leg(briefs))
    deps = _deps(confirm_next_part=True)

    await _drive(build_next_part(deps, _Author(), go_ahead=True))

    assert len(briefs) == 1 and "Build the part 'Complaint list'" in briefs[0]
    assert todo.building(deps.plan) == "Complaint list"


def _next_part_answer(approved: bool, plan: dict[str, Any]) -> AppAuthorInput:
    return AppAuthorInput(
        request="Build it" if approved else "Skip",
        app=dict(APP), plan=plan,
        waiting={"tool_call_id": "next_1", "next_part": "Daily summary", "operations": []},
        answer=CardAnswer(card_id="next_1", approved=approved),
    )


async def test_yes_on_the_next_part_card_builds_that_part(monkeypatch):
    briefs: list[str] = []
    monkeypatch.setattr(legs, "stream_agent_leg", _proposing_leg(briefs))
    plan = todo.new_plan("Complaints", PARTS)
    todo.mark(plan, "Complaint list", todo.BUILT)

    _, output = await _run(AppAuthor(_Author()), _next_part_answer(True, plan), AppAuthorPorts())

    assert len(briefs) == 1 and "Build the part 'Daily summary'" in briefs[0]
    assert output.resolved["status"] == "answered"
    assert output.waiting_for == "card", "the part's own card now waits"
    assert output.building_part == "Daily summary"


async def test_skip_on_the_next_part_card_asks_about_the_one_after(monkeypatch):
    briefs: list[str] = []
    monkeypatch.setattr(legs, "stream_agent_leg", _proposing_leg(briefs))
    plan = todo.new_plan("Complaints", PARTS + [
        {"name": "Weekly report", "kind": "workflow", "does": "Sums up the week", "uses": []},
    ])
    todo.mark(plan, "Complaint list", todo.BUILT)

    _, output = await _run(AppAuthor(_Author()), _next_part_answer(False, plan), AppAuthorPorts())

    assert briefs == []
    assert [i["status"] for i in output.plan["items"]] == ["built", "skipped", "todo"]
    assert output.waiting["next_part"] == "Weekly report"
    assert output.resolved["status"] == "declined"


def test_the_agent_reads_the_plan_every_turn():
    deps = _deps()
    todo.mark(deps.plan, "Complaint list", todo.BUILT)
    todo.mark(deps.plan, "Daily summary", todo.BUILDING)
    receipt = _app_state_receipt(deps)
    assert "The build plan for 'Complaints' (1 of 2 built):" in receipt
    assert "✓ Complaint list — built" in receipt
    assert "▶ Daily summary — being built" in receipt


def test_the_plan_rides_the_chat_state():
    state = ConversationState(plan=todo.new_plan("Complaints", PARTS))
    assert ConversationState.from_dict(state.to_dict()).plan == state.plan
    # Waiting on a card or a question never touches it.
    state.wait_on_card({"tool_call_id": "c1"})
    state.set_idle()
    assert state.plan is not None


# ── A whole build, on its own ──


def _scripted_model(calls: list[tuple[str, dict]]) -> FunctionModel:
    """Plays `calls` in order across runs; ("say", {}) ends a turn in words."""
    state = {"i": 0}

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if state["i"] < len(calls):
            name, args = calls[state["i"]]
            state["i"] += 1
            if name != "say":
                return ModelResponse(parts=[ToolCallPart(tool_name=name, args=args)])
        return ModelResponse(parts=[TextPart("Here you go.")])

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[Any]:
        part = respond(messages, info).parts[0]
        if isinstance(part, TextPart):
            yield part.content
        else:
            yield {0: DeltaToolCall(name=part.tool_name, json_args=json.dumps(part.args))}

    return FunctionModel(respond, stream_function=stream)


class _Templates:
    async def search_templates(self, query: str, account_id: str) -> list[dict]:
        return []

    async def get_workflow(self, workflow_id, account_id, *, caller):
        return None


class _Apps:
    def __init__(self) -> None:
        self.created: list[Any] = []
        self.bound: list[tuple[str, str]] = []

    async def create_app(self, body, *, account_id, caller):
        self.created.append(body)
        return SimpleNamespace(id="app_new")

    async def bind_planned_section(self, app_id, *, section_name, workflow_id, account_id, caller):
        self.bound.append((section_name, workflow_id))
        return "sec_1"


class _Pieces:
    """Every part proposes a card; approving it saves the part."""

    def __init__(self) -> None:
        self.briefs: list[str] = []

    async def propose(self, brief: str, *, stream: Any) -> PieceResult:
        self.briefs.append(brief)
        return PieceResult(
            outcome="card",
            call={"tool_call_id": f"part_{len(self.briefs)}", "tool_name": "apply",
                  "args": {"operations": []}},
            preview={"changes": [], "missing": []},
            waiting={"agent": "workflow_authoring", "tool": "apply", "description": brief},
        )

    async def apply(self, waiting: dict[str, Any], answer: dict[str, Any]):
        yield PieceResult(
            outcome="saved",
            saved={"workflow_id": f"wf_{waiting['tool_call_id']}", "version_id": "v1",
                   "name": "Complaint list"},
            resolution={"tool_call_id": waiting["tool_call_id"], "status": "answered"},
        )


async def test_the_app_author_builds_an_app_on_its_own():
    """Request → plan card → "Build it" → part 1's card → approve → part 1 is in
    the app and the next part is offered first. Each run takes only its input
    and gives back what the next run needs."""
    parts = [
        {"name": "Complaints", "kind": "workflow", "section": True,
         "entity": "Complaint", "columns": ["Customer", "Issue"],
         "stages": ["New", "Resolved"], "arrives": "WhatsApp", "keeps": "Airtable",
         "uses": ["WhatsApp", "Airtable"], "does": "every complaint, to resolved",
         "description": "complaints arrive on WhatsApp; track them to resolved"},
        {"name": "Daily summary", "kind": "workflow", "section": False, "uses": ["Gmail"],
         "does": "emails you the day's count", "description": "email me the count at 7pm"},
    ]
    model = _scripted_model([
        ("find_ready_made", {"description": "track complaints"}),
        ("propose_plan", {"name": "Complaints", "parts": parts,
                          "accent": "rose", "glyph": "tickets"}),
        ("say", {}),
        # The first part's build brief, answered by composing it.
        ("compose_automation", {"description": "keep every complaint"}),
        ("say", {}),
    ])
    author = AppAuthor(AppAuthoringAgent(FakeModelProvider(model)))
    apps, pieces = _Apps(), _Pieces()
    ports = AppAuthorPorts(apps=apps, workflow=_Templates(), pieces=pieces)
    app = {"id": "app_new", "name": "Complaints", "status": "draft"}

    # 1. The request: a plan to approve. No app existed; the draft is made to show it.
    events, first = await _run(author, AppAuthorInput(request="track customer complaints"), ports)
    assert first.waiting_for == "card" and first.waiting["build_plan"]["name"] == "Complaints"
    assert first.card_preview["target"]["kind"] == "app"
    assert first.created_app == {"id": "app_new", "name": "Complaints"}
    assert any(isinstance(e, Card) for e in events), "the card is shown live too"

    # 2. "Build it": the plan becomes the to-do, and part 1 is composed to its card.
    _, second = await _run(author, AppAuthorInput(
        request="Build it", app=app, waiting=first.waiting,
        answer=CardAnswer(card_id=first.waiting["tool_call_id"], approved=True),
    ), ports)
    assert [i["status"] for i in second.plan["items"]] == ["building", "todo"]
    assert second.waiting_for == "card"
    assert second.waiting["compose"]["agent"] == "workflow_authoring"
    assert len(pieces.briefs) == 1

    # 3. Part 1's card approved: it is saved, put into the app, and part 2 is
    #    offered before anything more is built.
    _, third = await _run(author, AppAuthorInput(
        request="Approve", app=app, plan=second.plan, waiting=second.waiting,
        answer=CardAnswer(card_id=second.waiting["tool_call_id"], approved=True),
    ), ports)
    assert apps.bound == [("Complaints", "wf_part_1")]
    assert [i["status"] for i in third.plan["items"]] == ["built", "todo"]
    assert third.waiting["next_part"] == "Daily summary"
    assert third.card_preview["changes"][0]["uses"] == ["Gmail"]
    assert len(pieces.briefs) == 1, "part 2 waits for a yes"


async def test_a_failed_run_still_hands_back_what_it_did(monkeypatch):
    """Part 1 is saved and in the app; building part 2 then blows up. The plan
    must come back with part 1 built before the error goes on."""

    async def exploding_leg(target, context, state, *, carries_history=False, resume=None):
        raise RuntimeError("part 2 blew up")
        yield None  # pragma: no cover

    monkeypatch.setattr(legs, "stream_agent_leg", exploding_leg)
    plan = todo.new_plan("Complaints", PARTS)
    todo.mark(plan, "Complaint list", todo.BUILDING)
    apps, pieces = _Apps(), _Pieces()
    input = AppAuthorInput(
        request="Approve", app=dict(APP), plan=plan, confirm_next_part=False,
        waiting={"tool_call_id": "part_1", "operations": [], "user_message": "x",
                 "compose": {"agent": "workflow_authoring", "tool": "apply", "description": "b"}},
        answer=CardAnswer(card_id="part_1", approved=True),
    )

    got: list[Any] = []
    try:
        ports = AppAuthorPorts(apps=apps, pieces=pieces)
        async for item in AppAuthor(_Author()).run(input, ports, auth=AUTH):
            got.append(item)
    except RuntimeError:
        pass
    else:
        raise AssertionError("the error must still reach the caller")

    output = got[-1]
    assert isinstance(output, AppAuthorOutput)
    assert apps.bound == [("Complaint list", "wf_part_1")]
    assert [i["status"] for i in output.plan["items"]][0] == "built"

