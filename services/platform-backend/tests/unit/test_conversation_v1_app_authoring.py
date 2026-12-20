"""App-scoped conversations: one session authors an app plus its pieces.

The load-bearing contracts:

  * the focus round-trips — claim carries it into the turn, a turn that moves
    it writes it back, so resume reopens where the user was
  * an app session never binds to a piece it authored; the piece becomes the
    focus instead
  * every plan card names its target artifact, defaulting to the session's
    bound workflow so existing single-workflow flows are unchanged
  * the app author registers and routes on scope=app, and the kind classifier
    is never consulted for it
  * tool refs are validated against the session's pieces — an unknown ref is a
    loud retryable error, never a silent no-op
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.tools import DeferredToolRequests
from tests.fakes import FakeCatalog, FakeModelProvider, RecordingApps

from repkate_backend.modules.conversation_service_v1.agents.app_author import build as app_build
from repkate_backend.modules.conversation_service_v1.agents.app_author import plan as todo
from repkate_backend.modules.conversation_service_v1.agents.app_author import run as app_run
from repkate_backend.modules.conversation_service_v1.agents.app_author.agent import (  # noqa: E501
    AppAuthoringAgent,
)
from repkate_backend.modules.conversation_service_v1.agents.app_author.contract import (
    AppAuthorInput,
    AppAuthorOutput,
    CardAnswer,
)
from repkate_backend.modules.conversation_service_v1.agents.app_author.deps import AppAuthorDeps
from repkate_backend.modules.conversation_service_v1.agents.app_author.ports import (
    AppAuthorPorts,
    PieceResult,
)
from repkate_backend.modules.conversation_service_v1.agents.app_author.run import AppAuthor
from repkate_backend.modules.conversation_service_v1.agents.events import TurnStream
from repkate_backend.modules.conversation_service_v1.agents.leg import stream_agent_leg
from repkate_backend.modules.conversation_service_v1.agents.registry import AGENTS
from repkate_backend.modules.conversation_service_v1.chat_engine.adapters import (
    app_author as app_adapter,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.adapters.pieces import (
    ChatPieceBuilder,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.interactions import (
    plan_approval_from_outputs,
)
from repkate_backend.modules.conversation_service_v1.models import SessionScope
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.conversation_service_v1.runtime.state import (
    ClaimedTurn,
    ConversationState,
)
from repkate_backend.modules.conversation_service_v1.schemas import SessionCreate
from repkate_backend.modules.conversation_service_v1.services.conversation_service import (
    ConversationService,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService

PIECES = [
    {"id": "wf_orders", "name": "Orders", "description": "Order", "status": "ready"},
    {"id": "wf_invoices", "name": "Invoices", "description": "", "status": "pending"},
]

TEMPLATE_DOC = {
    "schemaVersion": "workflow.v1",
    "workflowId": "invoice_chaser",
    "version": "1.0",
    "name": "Invoice Chaser",
    "inputs": [
        {"name": "sheet_url", "type": "string", "required": True, "label": "Sheet URL"},
    ],
    "triggers": [
        {"id": "tr_daily", "capabilityRef": "logic.schedule.cron",
         "input": {"cron": "0 9 * * *"}},
    ],
    "steps": [
        {"id": "st_chase", "capabilityRef": "connector.gmail.send_email", "input": {}},
    ],
}


class _TemplatePort:
    def __init__(self) -> None:
        self.created: list[dict] = []

    async def get_template(self, template_id: str, account_id: str) -> dict | None:
        return {"workflowJson": TEMPLATE_DOC} if template_id == "tpl_chase" else None

    async def search_templates(self, query: str, account_id: str) -> list[dict]:
        if "invoice" in query.lower():
            return [{"template_id": "tpl_chase", "name": "Invoice Chaser",
                     "one_line": "Chases unpaid invoices."}]
        return []

    async def get_workflow(self, workflow_id, account_id, *, caller):
        return None

    async def create_draft(self, *, account_id, user_id, name, config, template_id=None):
        self.created.append({"name": name, "config": config})
        return SimpleNamespace(id="workflow_new", name=name, draft_version_id="v1")


def _app_context(**overrides: Any) -> AppAuthorDeps:
    """What the app author itself runs on — no chat context anywhere."""
    values: dict[str, Any] = {
        "auth": AuthClaims(user_id="u1", account_id="a1"),
        "conversation_id": "s1",
        "message_id": "message_app_001",
        "app_id": "app_1",
        "app_summary": {
            "id": "app_1", "name": "Order Desk", "description": "", "status": "active",
        },
        "pieces": list(PIECES),
        "user_message": "set up invoice chasing",
        "ports": AppAuthorPorts(workflow=_TemplatePort(), catalog=FakeCatalog()),
    }
    values.update(overrides)
    return AppAuthorDeps(**values)


def _chat_context(**overrides: Any) -> AgentContext:
    """The chat's own turn context, for the chat-layer seams."""
    values: dict[str, Any] = {
        "auth": AuthClaims(user_id="u1", account_id="a1"),
        "conversation_id": "s1",
        "message_id": "message_app_001",
        "scope": "app",
        "app_id": "app_1",
        "app_summary": {
            "id": "app_1", "name": "Order Desk", "description": "", "status": "active",
        },
        "pieces": list(PIECES),
        "user_message": "set up invoice chasing",
        "ports": ToolPorts(capability=None, workflow=_TemplatePort(), catalog=FakeCatalog()),
    }
    values.update(overrides)
    return AgentContext(**values)


async def _run_author(
    input: AppAuthorInput, ports: AppAuthorPorts, agent: Any = None,
) -> tuple[list[Any], AppAuthorOutput]:
    """One run of the app author on its own: no intent agent, no chat state."""
    author = AppAuthor(agent or AppAuthoringAgent(FakeModelProvider(_scripted_model([], []))))
    events: list[Any] = []
    output: AppAuthorOutput | None = None
    async for item in author.run(input, ports, auth=AuthClaims(user_id="u1", account_id="a1")):
        if isinstance(item, AppAuthorOutput):
            output = item
        else:
            events.append(item)
    assert output is not None
    return events, output


def _scripted_model(calls: list[tuple[str, dict]], recorded: list[str]) -> FunctionModel:
    """Plays `calls` in order, recording each tool result, then answers text.
    A retry-prompt (a rejected call) also advances to the next scripted move."""
    state = {"i": 0}

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        if last.part_kind in ("tool-return", "retry-prompt"):
            recorded.append(str(getattr(last, "content", "")))
        if state["i"] < len(calls):
            name, args = calls[state["i"]]
            state["i"] += 1
            return ModelResponse(parts=[ToolCallPart(tool_name=name, args=args)])
        return ModelResponse(parts=[TextPart("done")])

    async def stream_respond(
        messages: list[ModelMessage], info: AgentInfo,
    ) -> AsyncIterator[Any]:
        response = respond(messages, info)
        part = response.parts[0]
        if isinstance(part, TextPart):
            yield part.content
        else:
            yield {0: DeltaToolCall(name=part.tool_name, json_args=json.dumps(part.args))}

    return FunctionModel(respond, stream_function=stream_respond)


async def _run_leg(agent: AppAuthoringAgent, context: AgentContext) -> None:
    async for _ in stream_agent_leg(agent, context, None):
        pass


# ── Phase 1: scope, columns, focus threading ──


async def test_app_session_stores_app_id_and_other_scopes_ignore_it():
    class _Repo:
        async def create_session(self, row):
            return row

    service = ConversationService(_Repo())  # type: ignore[arg-type]
    row = await service.create_session(
        "u1", "a1", SessionCreate(scope=SessionScope.app, app_id="app_1"),
    )
    assert row.scope == SessionScope.app and row.app_id == "app_1"
    assert row.focus_ref is None, "a fresh app session looks at the app itself"
    row = await service.create_session(
        "u1", "a1", SessionCreate(scope=SessionScope.control_plane, app_id="app_1"),
    )
    assert row.app_id is None


async def test_claim_threads_scope_app_and_focus_into_the_context():
    service = ConversationService.__new__(ConversationService)
    service._workflow_port = None
    service._app_repository = None
    service._app_service = None
    service.kind_classifier = None
    claim = ClaimedTurn(
        action="granted", state=ConversationState(),
        scope="app", app_id="app_1", focus_ref="wf_orders",
    )

    async def _fake_claim(*args, **kwargs):
        return claim

    class _Repo:
        claim_chat_turn = staticmethod(_fake_claim)

    service._repo = _Repo()
    service._catalog_service = None
    _, context = await service.claim_turn(
        "s1", AuthClaims(user_id="u1", account_id="a1"), "hello",
    )
    assert (context.scope, context.app_id, context.focus_ref) == (
        "app", "app_1", "wf_orders",
    )
    assert not context.focus_moved, "an unmoved focus must not be re-persisted"


class _RecordingRepo:
    def __init__(self) -> None:
        self.kwargs: dict = {}

    async def complete_chat_turn(self, session_id, message_row, **kwargs):
        self.kwargs = kwargs
        return message_row

    async def resolve_pending_card(self, session_id, tool_call_id, **kwargs):
        return None

    async def mark_plan_parts(self, session_id, statuses):
        return None


async def _complete(context: AgentContext) -> dict:
    repo = _RecordingRepo()
    service = ConversationService(repo)  # type: ignore[arg-type]
    await service.complete_turn_from_context("s1", context, ConversationState())
    return repo.kwargs


async def test_moved_focus_persists_and_unmoved_focus_does_not():
    moved = await _complete(
        AgentContext(scope="app", focus_ref="wf_orders", focus_moved=True)
    )
    assert moved["focus_changed"] is True and moved["focus_ref"] == "wf_orders"
    untouched = await _complete(AgentContext(scope="app", focus_ref="wf_orders"))
    assert untouched["focus_changed"] is False


async def test_app_scope_save_moves_focus_to_the_piece_instead_of_binding():
    context = AgentContext(
        scope="app",
        agent_outputs={"saved_workflow": {"workflow_id": "wf_new", "name": "Invoices"}},
    )
    kwargs = await _complete(context)
    assert kwargs["workflow_id"] is None, "the session stays the APP's"
    assert kwargs["workflow_name"] is None
    assert kwargs["focus_changed"] is True and kwargs["focus_ref"] == "wf_new"


async def test_workflow_scope_save_still_binds_exactly_as_before():
    context = AgentContext(
        agent_outputs={"saved_workflow": {"workflow_id": "wf_1", "name": "Email"}},
    )
    kwargs = await _complete(context)
    assert kwargs["workflow_id"] == "wf_1" and kwargs["workflow_name"] == "Email"
    assert kwargs["focus_changed"] is False


# ── Phase 1: the card contract ──


def _pending_outputs(target: dict | None = None) -> dict:
    preview: dict[str, Any] = {"changes": [], "missing": []}
    if target is not None:
        preview["target"] = target
    return {
        "pending_approval": [
            {"tool_call_id": "call_1", "tool_name": "apply_workflow_operations",
             "args": {"operations": []}}
        ],
        "pending_preview": preview,
    }


def test_card_target_defaults_to_the_bound_workflow():
    card = plan_approval_from_outputs(_pending_outputs(), workflow_id="wf_1")
    assert card is not None
    assert card.event_value()["target"] == {"kind": "workflow", "id": "wf_1"}


def test_card_target_is_null_id_before_anything_exists():
    card = plan_approval_from_outputs(_pending_outputs())
    assert card.event_value()["target"] == {"kind": "workflow", "id": None}


def test_card_target_stashed_by_the_leg_wins():
    card = plan_approval_from_outputs(
        _pending_outputs(target={"kind": "app", "id": "app_1"}), workflow_id="wf_1",
    )
    assert card.event_value()["target"] == {"kind": "app", "id": "app_1"}


# ── Phase 2: registration + routing ──


def test_app_author_is_registered():
    assert AGENTS["app_authoring"] is AppAuthoringAgent


def test_scope_app_routes_to_the_app_author_and_others_keep_kind_routing():
    context = AgentContext(scope="app", kind="workflow")
    assert context.subject.authoring_route(context.kind)[0] == "app_authoring"
    context = AgentContext(kind="workflow")
    assert context.subject.authoring_route(context.kind) == (
        "workflow_authoring", "apply_workflow_operations",
    )


async def test_kind_classifier_is_not_consulted_for_app_scope():
    class _NeverClassifier:
        async def classify(self, message, *, conversation_id=""):
            raise AssertionError("app scope must never reach the classifier")

    service = ConversationService(None, kind_classifier=_NeverClassifier())  # type: ignore[arg-type]
    claim = ClaimedTurn(action="granted", scope="app", app_id="app_1")
    assert await service._turn_kind(claim, None, "build me an app", "s1") == "workflow"


# ── Phase 2: the tools ──


async def test_set_focus_rejects_an_unknown_piece_loudly():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("set_focus", {"ref": "wf_nope"})], recorded,
    )))
    context = _app_context()

    await _run_leg(agent, context)

    assert not context.focus_moved, "an unknown ref must be a no-op on the focus"
    assert any("unknown piece 'wf_nope'" in r and "wf_orders" in r for r in recorded), (
        "the retry must name the real pieces so the model can correct itself"
    )


async def test_set_focus_moves_and_marks_the_focus_for_persistence():
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("set_focus", {"ref": "wf_invoices"})], [],
    )))
    context = _app_context()

    await _run_leg(agent, context)

    assert context.focus_ref == "wf_invoices" and context.focus_moved


async def test_set_focus_app_returns_to_the_app_itself():
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("set_focus", {"ref": "app"})], [],
    )))
    context = _app_context(focus_ref="wf_orders")

    await _run_leg(agent, context)

    assert context.focus_ref == "" and context.focus_moved


async def test_get_app_state_returns_receipts_not_documents():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([("get_app_state", {})], recorded)))
    context = _app_context()

    await _run_leg(agent, context)

    receipt = recorded[0]
    assert "Order Desk" in receipt and "wf_orders" in receipt and "wf_invoices" in receipt
    assert "focused on: the app itself" in receipt
    assert "capabilityRef" not in receipt, "receipts, never workflow documents"


async def test_instantiate_template_proposes_a_plan_whose_card_names_a_new_target():
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("instantiate_template", {"template_id": "tpl_chase"})], [],
    )))
    context = _app_context()

    await _run_leg(agent, context)

    pending = context.agent_outputs["pending_approval"]
    assert pending[0]["tool_name"] == "instantiate_template"
    assert context.agent_outputs["pending_template_id"] == "tpl_chase", (
        "the approve turn must resume deterministically, never through the agent"
    )
    card = plan_approval_from_outputs(context.agent_outputs, workflow_id="")
    assert card.event_value()["target"] == {"kind": "workflow", "id": None}, (
        "a NEW piece has no id until the user approves"
    )
    assert "inputs.sheet_url" in [m["key"] for m in card.event_value()["missing"]]


async def test_instantiate_template_rejects_an_unknown_template_loudly():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("instantiate_template", {"template_id": "tpl_missing"})], recorded,
    )))
    context = _app_context()

    await _run_leg(agent, context)

    assert "pending_approval" not in context.agent_outputs
    assert any("unknown template 'tpl_missing'" in r for r in recorded)


async def test_compose_automation_unwired_is_an_honest_receipt():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("compose_automation", {"description": "chase invoices"})], recorded,
    )))
    context = _app_context()

    await _run_leg(agent, context)

    # No author wired (partial container): the gap is stated honestly and —
    # since the model speaks it back — carries none of the forbidden internal
    # vocabulary a live probe caught it parroting to the user.
    assert "can't be added yet" in recorded[0]
    lowered = recorded[0].lower()
    assert not any(w in lowered for w in ("template", "automation", "scratch"))
    assert "saved_workflow" not in context.agent_outputs
    assert "pending_approval" not in context.agent_outputs


class _FakeAuthor:
    """A kind's author as the compose tool sees it: `agent.run` on the shared
    deps, returning a paused apply call, and `apply_result` unpacking it."""

    def __init__(self, output: Any) -> None:
        self.output = output
        self.prompts: list[str] = []

        class _Agent:
            async def run(
                agent_self, prompt: str, *, deps: AgentContext, usage_limits: Any = None,
            ) -> Any:
                self.prompts.append(prompt)
                deps.agent_outputs["pending_preview"] = {"changes": [], "missing": []}
                return SimpleNamespace(output=output)

        self.agent = _Agent()

    def apply_result(self, context: AgentContext, output: Any) -> None:
        if isinstance(output, DeferredToolRequests):
            context.agent_outputs["pending_approval"] = [
                {"tool_call_id": c.tool_call_id, "tool_name": c.tool_name,
                 "args": c.args_as_dict()} for c in output.approvals
            ]


class _FixedKind:
    def __init__(self, kind: str) -> None:
        self.kind = kind

    async def classify(self, message: str, *, conversation_id: str = "") -> str:
        return self.kind


class _FakePieces:
    """A pieces port that answers every brief the same way."""

    def __init__(self, result: PieceResult) -> None:
        self.result = result
        self.briefs: list[str] = []

    async def propose(self, brief: str, *, stream: TurnStream) -> PieceResult:
        self.briefs.append(brief)
        return self.result


async def test_compose_automation_asks_the_piece_builder_and_pauses_on_its_card():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("compose_automation", {"description": "every evening email me the open count"})],
        recorded,
    )))
    waiting = {
        "agent": "agent_workflow_authoring", "tool": "apply_agent_operations",
        "description": "the brief",
    }
    pieces = _FakePieces(PieceResult(
        outcome="card",
        call={"tool_call_id": "call_compose", "tool_name": "apply_agent_operations",
              "args": {"operations": []}},
        preview={"changes": [], "missing": []},
        waiting=waiting,
    ))
    context = _app_context(ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), pieces=pieces,
    ))

    await _run_leg(agent, context)

    assert pieces.briefs[0].startswith("every evening email me the open count")
    assert "Already in this app" in pieces.briefs[0] and "'Orders'" in pieces.briefs[0], (
        "what the app holds rides with the brief by code, not by the model's paraphrase"
    )
    assert "Plan proposed" in recorded[0]
    # The card names a NEW piece, and the plan resumes on the piece's builder.
    assert context.agent_outputs["pending_preview"]["target"] == {"kind": "workflow", "id": None}
    assert context.agent_outputs["pending_compose"] == waiting
    card = plan_approval_from_outputs(context.agent_outputs)
    assert card is not None and card.event_value()["tool_call_id"] == "call_compose"
    # …and the card left waiting carries that builder, never the app author
    # (which has no apply tool).
    left, kind = app_run._waiting(context, AppAuthorInput())
    assert kind == "card" and left["compose"] == waiting


async def test_the_chat_builds_a_piece_with_its_kinds_author():
    paused = DeferredToolRequests(approvals=[ToolCallPart(
        tool_name="apply_agent_operations",
        args={"operations": [{"op": "set_instructions", "instructions": "count"}]},
        tool_call_id="call_compose",
    )])
    author = _FakeAuthor(paused)
    from repkate_backend.modules.conversation_service_v1.chat_engine.orchestrator import (
        Orchestrator,
    )

    builder = ChatPieceBuilder(
        Orchestrator(
            {"agent_workflow_authoring": author}, kind_classifier=_FixedKind("agent_workflow"),
        ),
        _chat_context(),
    )
    result = await builder.propose("every evening email me the open count", stream=TurnStream())

    assert author.prompts == ["every evening email me the open count"]
    assert result.outcome == "card" and result.call["tool_call_id"] == "call_compose"
    assert (result.waiting["agent"], result.waiting["tool"]) == (
        "agent_workflow_authoring", "apply_agent_operations",
    )
    assert result.waiting["description"] == author.prompts[0], "the resume replays the brief"


async def test_compose_automation_relays_a_refusal_without_a_card():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("compose_automation", {"description": "do the impossible"})], recorded,
    )))
    context = _app_context(ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(),
        pieces=_FakePieces(PieceResult(outcome="refused", text="No provider reads that data.")),
    ))

    await _run_leg(agent, context)

    assert "could not be planned" in recorded[0]
    assert "No provider reads that data." in recorded[0]
    assert "pending_approval" not in context.agent_outputs
    assert "pending_compose" not in context.agent_outputs


# ── Phase 3: the approved piece attaches to the app ──


class _SavedTemplates:
    """A templates port whose card saves the piece 'Invoice Chaser'."""

    async def apply(self, waiting, answer):
        yield PieceResult(
            outcome="saved",
            saved={"workflow_id": "workflow_new", "version_id": "v1", "name": "Invoice Chaser"},
            resolution={"tool_call_id": waiting["tool_call_id"], "status": "answered"},
        )


async def _approve_template(apps: Any, **overrides: Any) -> AppAuthorOutput:
    """Approve a template card on the app author itself."""
    values: dict[str, Any] = {
        "request": "Approve & build",
        "app": {"id": "app_1", "name": "Order Desk", "description": "", "status": "active"},
        "pieces": list(PIECES),
        "waiting": {
            "tool_call_id": "tpl_call_1", "template_id": "tpl_chase",
            "operations": [], "user_message": "set up invoice chasing",
        },
        "answer": CardAnswer(card_id="tpl_call_1", approved=True),
    }
    values.update(overrides)
    _, output = await _run_author(
        AppAuthorInput(**values), AppAuthorPorts(apps=apps, templates=_SavedTemplates()),
    )
    return output


async def _approve_template_in_chat(context: AgentContext) -> list[Any]:
    from repkate_backend.modules.conversation_service_v1.chat_engine.template_setup import (
        resume_template_plan,
    )

    pending = {
        "tool_call_id": "tpl_call_1", "template_id": "tpl_chase",
        "operations": [], "user_message": "set up invoice chasing",
    }
    response = {
        "tool_call_id": "tpl_call_1", "approved": True,
        "operations": [
            {"op": "set_workflow_input", "name": "sheet_url", "value": "https://sheet"},
        ],
    }
    return [event async for event in resume_template_plan(context, pending, response)]


def _said(context: AgentContext) -> str:
    return context.agent_outputs["result"]["text"]


async def test_approved_piece_saves_then_attaches_as_a_section():
    apps = RecordingApps()

    output = await _approve_template(apps)

    assert output.saved["workflow_id"] == "workflow_new"
    assert apps.sections == [("app_1", "workflow_new", "Invoice Chaser")], (
        "attached to the app through add_section, workflow reused"
    )
    assert apps.created_apps == [], "an existing app is never re-created"
    assert "added to your app" in output.reply
    assert output.focus == "workflow_new", "the new part is what the chat looks at next"
    assert output.resolved["status"] == "answered" and output.waiting is None


async def test_a_saved_piece_fills_the_planned_section_of_the_part_being_built():
    apps = RecordingApps()
    # The plan called it "Complaint list"; the author saved it as "Invoice
    # Chaser". The PART's name is what binds — never the saved name.
    apps.planned = {"complaint list": "sec_planned"}
    plan = todo.new_plan("Order Desk", [{"name": "Complaint list"}])
    todo.mark(plan, "Complaint list", todo.BUILDING)

    output = await _approve_template(apps, plan=plan)

    assert apps.bound == [("app_1", "sec_planned", "workflow_new")]
    assert apps.sections == [], "no second section beside the planned one"
    assert "added to your app" in output.reply
    assert output.plan["items"][0]["status"] == "built"


async def test_a_refused_part_does_not_end_the_build():
    import repkate_backend.modules.conversation_service_v1.agents.leg as mod

    briefs: list[str] = []

    class _Author:
        agent = SimpleNamespace(name="stub")

        def build_prompt(self, context, state):
            return "x"

        def apply_result(self, context, output):
            pass

    async def _fake_leg(target, context, state, *, carries_history=False, resume=None):
        briefs.append(context.prompt_override)
        if "Build the part 'Weekly" in context.prompt_override:
            # The second part proposes a plan — the build pauses here.
            context.agent_outputs["pending_approval"] = [
                {"tool_call_id": "c2", "tool_name": "apply_workflow_operations",
                 "args": {"operations": []}}
            ]
        else:
            # The first part is refused: text only, nothing to approve.
            context.agent_outputs["result"] = {"text": "Due-date reminders can't be added yet."}
        if False:
            yield None

    class _DocPort(_TemplatePort):
        async def get_workflow(self, workflow_id, account_id, *, caller):
            return {"workflowJson": {
                "triggers": [{"id": "t", "capabilityRef": "connector.gmail.new_email",
                              "name": "New vendor invoice email"}],
                "steps": [{"id": "s", "capabilityRef": "connector.google_sheets.insert_row",
                           "name": "Record unpaid invoice"}],
            }}

    context = _app_context(
        pieces=[{"id": "wf_1", "name": "Vendor invoices", "description": "", "status": "ready"}],
        ports=AppAuthorPorts(workflow=_DocPort(), catalog=FakeCatalog()),
    )
    context.plan = todo.new_plan("Invoices", [
        {"name": "Due-date reminders", "description": "remind 3 days before due"},
        {"name": "Weekly unpaid summary", "description": "weekly Slack summary"},
    ])
    # Asking before each part is off: the build goes straight on.
    context.confirm_next_part = False
    original = mod.stream_agent_leg
    mod.stream_agent_leg = _fake_leg
    try:
        async for _ in app_build.build_next_part(context, _Author(), go_ahead=True):
            pass
    finally:
        mod.stream_agent_leg = original

    assert len(briefs) == 2, "the refusal moved straight on to the next part"
    assert "Vendor invoices" in briefs[0], "each builder is told what is already in the app"
    assert "google_sheets · insert_row — Record unpaid invoice" in briefs[0], (
        "and HOW each existing part keeps its records, step by step"
    )
    assert context.agent_outputs["building_part"] == "Weekly unpaid summary"
    assert [i["status"] for i in context.plan["items"]] == ["skipped", "building"]
    assert "can't be added yet" in context.agent_outputs["result"]["text"]


def test_the_plan_survives_a_part_asking_a_question_first():

    # Turn 1: Build it composed part 1, which ASKED instead of proposing.
    context = _app_context()
    context.plan = todo.new_plan(
        "Complaints", [{"name": "Complaint list"}, {"name": "Daily summary"}],
    )
    todo.mark(context.plan, "Complaint list", todo.BUILDING)
    context.agent_outputs["building_part"] = "Complaint list"
    context.agent_outputs["clarification"] = {"items": [{"key": "store", "question": "Where?"}]}
    context.agent_outputs["pending_compose"] = {
        "agent": "workflow_authoring", "tool": "apply_workflow_operations", "description": "d",
    }
    carried, kind = app_run._waiting(context, AppAuthorInput())
    assert kind == "question"
    assert "build_queue" not in carried, "the plan is kept on its own, never on the question"

    # Turn 2: the answer arrives on a fresh run with the saved plan.
    answer = _app_context(plan=context.plan)
    app_run._restore(answer, carried)
    assert answer.agent_outputs["building_part"] == "Complaint list"
    assert todo.next_part(answer.plan)["name"] == "Complaint list"


def test_a_card_from_before_the_plan_still_carries_its_build():
    """Cards saved before the plan existed carried the queue themselves."""
    context = _app_context()
    app_run._restore(context, {
        "building_part": "Complaint list", "build_queue": [{"name": "Daily summary"}],
    })
    assert [(i["name"], i["status"]) for i in context.plan["items"]] == [
        ("Complaint list", "building"), ("Daily summary", "todo"),
    ]
    assert context.agent_outputs["building_part"] == "Complaint list"


async def test_first_piece_with_no_app_creates_the_app_around_it():
    apps = RecordingApps()

    output = await _approve_template(apps, app={}, pieces=[])

    assert len(apps.created_apps) == 1
    made = apps.created_apps[0]
    # Draft app, named after the piece, carrying the section in the same call —
    # the exact shape the builder's create uses.
    assert made.draft is True and made.name == "Invoice Chaser"
    assert [sec.workflow_id for sec in made.sections] == ["workflow_new"]
    assert output.created_app == {"id": "app_new", "name": "Invoice Chaser"}
    # The chat keeps it, and complete_turn_from_context persists that binding once.
    context = AgentContext(scope="app")
    app_adapter._keep(context, output)
    assert context.app_id == "app_new"
    kwargs = await _complete(context)
    assert kwargs["app_id"] == "app_new"


async def test_ordinary_app_turns_never_rewrite_the_app_binding():
    kwargs = await _complete(AgentContext(scope="app", app_id="app_1"))
    assert kwargs["app_id"] is None, "no created_app this turn -> no write"


async def test_attach_failure_is_said_and_the_piece_stays_saved():
    output = await _approve_template(RecordingApps(fail=True))

    assert output.saved["workflow_id"] == "workflow_new", "the save is never rolled back"
    assert "couldn't add it into your app" in output.reply
    assert output.created_app is None


async def test_non_app_resume_is_byte_identical():
    port = _TemplatePort()
    context = _chat_context(scope="", app_id="", app_summary={}, pieces=[], ports=ToolPorts(
        capability=None, workflow=port, catalog=FakeCatalog(), apps=RecordingApps(),
    ))

    await _approve_template_in_chat(context)

    assert _said(context) == "'Invoice Chaser' is set up and saved as a draft."


# ── Phase 4: questions as cards, template discovery, the app shell ──


async def test_ask_user_puts_one_question_on_screen_with_plain_options():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([(
        "ask_user", {
            "key": "intake", "question": "Where do applications come from?",
            "options": ["a form", "my email", "WhatsApp", "a job portal",
                        "I have a spreadsheet already", "I'll add them myself"],
            "lead": "Candidates, moving Applied → Screened → Offer.",
        },
    )], recorded)))
    context = _app_context(app_id="", app_summary={}, pieces=[])

    await _run_leg(agent, context)

    assert context.agent_outputs["result"]["text"] == (
        "Candidates, moving Applied → Screened → Offer."
    ), "the lead is the turn's text, by code — not whatever the model wrote after"
    items = context.agent_outputs["clarification"]["items"]
    assert len(items) == 1
    assert items[0].input_type == "combobox", "chips plus a type-your-own box"
    assert items[0].options[-1] == "I'll add them myself"
    assert items[0].key == "intake"
    assert "on screen" in recorded[0] and "no other tool" in recorded[0]
    # The same shape the workflow author's ask_user writes: the persisted part
    # and the live event are both built from it (live probe: a dict here
    # crashed `_build_parts` and left the session stuck RUNNING).
    from repkate_backend.modules.conversation_service_v1.services.conversation_service import (
        _build_parts,
    )
    part = _build_parts(_chat_context(agent_outputs=context.agent_outputs))[0]
    assert part["type"] == "interaction" and part["interaction"]["kind"] == "clarification"
    assert part["interaction"]["items"][0]["options"][0] == "a form"


async def test_ask_user_rejects_a_non_choice_loudly():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("ask_user", {"key": "k", "question": "Which?", "options": ["only one"], "lead": "x"}),
        ("ask_user", {"key": "k", "question": "Which?", "options": ["a", "a"], "lead": "x"}),
    ], recorded)))
    context = _app_context()

    await _run_leg(agent, context)

    assert "clarification" not in context.agent_outputs
    assert any("at least 2" in r or "min_length" in r or "too_short" in r for r in recorded), (
        recorded
    )
    assert any("distinct" in r for r in recorded)


async def test_before_the_app_exists_a_reuse_question_is_allowed():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("ask_user", {"key": "reuse", "question": "Use 'Service Requests', or build fresh?",
                      "options": ["Use it", "Build fresh"],
                      "lead": "You already have one like this."}),
    ], recorded)))
    context = _app_context(app_id="", app_summary={}, pieces=[])

    await _run_leg(agent, context)

    assert context.agent_outputs["clarification"]["items"][0].key == "reuse"


async def test_find_ready_made_returns_receipts_never_documents():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "chase unpaid invoices"}),
        ("find_ready_made", {"description": "book a courier pickup"}),
    ], recorded)))
    context = _app_context()

    await _run_leg(agent, context)

    assert "tpl_chase · Invoice Chaser — Chases unpaid invoices." in recorded[0]
    assert "workflowJson" not in recorded[0] and "steps" not in recorded[0]
    assert "Nothing ready-made" in recorded[1] and "propose_plan" in recorded[1]


#: The look every scripted plan wears — the author must choose one.
_LOOK = {"accent": "indigo", "glyph": "tickets"}


def _plan_parts() -> list[dict]:
    return [
        {"name": "Complaints", "kind": "workflow", "section": True,
         "entity": "Complaint", "columns": ["Customer", "Issue", "Technician"],
         "stages": ["New", "Assigned", "Resolved"], "arrives": "WhatsApp",
         "keeps": "Airtable", "uses": ["WhatsApp", "Airtable"],
         "does": "every complaint, from first message to resolved",
         "description": "complaints arrive on WhatsApp; track them to resolved"},
        {"name": "Daily summary", "kind": "workflow", "section": False,
         "uses": ["Gmail"],
         "does": "emails you the day's count at 7 pm",
         "description": "every day at 7pm email me open and resolved counts"},
    ]


def _proposed_context(**overrides: Any) -> tuple[AppAuthoringAgent, AppAuthorDeps]:
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "track complaints"}),
        ("propose_plan", {"name": "Customer Complaints", "parts": _plan_parts(), **_LOOK}),
    ], [])))
    values: dict[str, Any] = {
        "app_id": "", "app_summary": {}, "pieces": [],
        "ports": AppAuthorPorts(
            workflow=_TemplatePort(), catalog=FakeCatalog(), apps=RecordingApps(),
        ),
    }
    values.update(overrides)
    return agent, _app_context(**values)


async def test_propose_plan_stashes_one_card_and_the_app_drawn_as_it_will_look():
    agent, context = _proposed_context()

    await _run_leg(agent, context)

    card = plan_approval_from_outputs(context.agent_outputs, workflow_id="")
    assert card is not None
    value = card.event_value()
    assert value["target"] == {"kind": "app", "id": None}
    # The card is a summary + Build — the plan lives in the pane, not the card.
    assert value["operations"] == [{"op": "rename_workflow", "name": "Customer Complaints"}]
    plan = context.agent_outputs["pending_build_plan"]
    assert [p["name"] for p in plan["parts"]] == ["Complaints", "Daily summary"]
    tracker = plan["parts"][0]
    assert tracker["section"] is True and tracker["stages"] == ["New", "Assigned", "Resolved"]
    # A section's spec is real — the app surface draws it with sample rows.
    cols = [c["name"] for c in tracker["spec"]["collection"]["columns"]]
    assert cols == ["subject", "customer", "issue", "technician", "state"]
    assert tracker["spec"]["planned"]["intake"] == "WhatsApp"
    assert plan["parts"][1]["section"] is False and "spec" not in plan["parts"][1]
    # The plan is shown AS the app: proposing creates the draft, with its
    # planned sections, so the pane frames the real renderer right away.
    apps = context.ports.apps
    made = apps.created_apps[0]
    assert made.draft is True and made.name == "Customer Complaints"
    assert [sec.name for sec in made.sections] == ["Complaints"]
    assert made.sections[0].planned_spec["archetype"] == "tracker"
    assert made.sections[0].workflow_id is None
    assert context.app_id == "app_new"
    assert context.agent_outputs["created_app"] == "app_new"


async def test_propose_plan_requires_a_search_first_and_refuses_with_an_app():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("propose_plan", {"name": "X", "parts": _plan_parts(), **_LOOK}),
    ], recorded)))
    context = _app_context(app_id="", app_summary={}, pieces=[])
    await _run_leg(agent, context)
    assert "pending_approval" not in context.agent_outputs
    assert any("find_ready_made" in r for r in recorded)

    recorded.clear()
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "x"}),
        ("propose_plan", {"name": "X", "parts": _plan_parts(), **_LOOK}),
    ], recorded)))
    context = _app_context()  # an app with BUILT pieces exists
    await _run_leg(agent, context)
    assert "pending_approval" not in context.agent_outputs
    assert any("already exists" in r for r in recorded)

    # Only planned rows so far → the plan may be proposed again (a change).
    apps = RecordingApps()
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "x"}),
        ("propose_plan", {"name": "X", "parts": _plan_parts(), **_LOOK}),
    ], [])))
    context = _app_context(pieces=[], ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), apps=apps,
    ))
    await _run_leg(agent, context)
    assert "pending_approval" in context.agent_outputs
    assert apps.replaced == ("app_1", ["Complaints"]), "planned rows refreshed in place"


async def test_the_plan_dresses_the_app_and_each_section_says_its_view():
    agent, context = _proposed_context()

    await _run_leg(agent, context)

    made = context.ports.apps.created_apps[0]
    assert (made.icon, made.accent) == ("tickets", "indigo")
    plan = context.agent_outputs["pending_build_plan"]
    assert (plan["accent"], plan["glyph"]) == ("indigo", "tickets")
    assert context.agent_outputs["pending_preview"]["look"] == {
        "accent": "indigo", "glyph": "tickets",
    }
    # Stages → a board unless the author said otherwise; the hint rides the spec.
    assert made.sections[0].planned_spec["view"] == "board"


async def test_an_unknown_look_or_view_is_refused_loudly():
    recorded: list[str] = []
    parts = _plan_parts()
    parts[0]["view"] = "kanban"
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "x"}),
        ("propose_plan", {"name": "X", "parts": _plan_parts(), "accent": "puce", "glyph": "tickets"}),
        ("propose_plan", {"name": "X", "parts": _plan_parts(), "accent": "rose", "glyph": "rocket"}),
        ("propose_plan", {"name": "X", "parts": _plan_parts(), **_LOOK}),
    ], recorded)))
    context = _app_context(app_id="", app_summary={}, pieces=[], ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), apps=RecordingApps(),
    ))
    await _run_leg(agent, context)
    assert any("accent must be one of" in r for r in recorded)
    assert any("glyph must be one of" in r for r in recorded)
    assert "pending_approval" in context.agent_outputs

    recorded.clear()
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "x"}),
        ("propose_plan", {"name": "X", "parts": parts, **_LOOK}),
        ("propose_plan", {"name": "X", "parts": _plan_parts(), **_LOOK}),
    ], recorded)))
    context = _app_context(app_id="", app_summary={}, pieces=[], ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), apps=RecordingApps(),
    ))
    await _run_leg(agent, context)
    assert any("view must be one of" in r for r in recorded)
    assert "pending_approval" in context.agent_outputs


async def test_an_accent_another_app_wears_is_refused_while_others_are_free():
    class _Apps(RecordingApps):
        async def list_apps(self, *, account_id):
            return [SimpleNamespace(id="app_9", accent="indigo"), SimpleNamespace(id="app_8", accent=None)]

    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "x"}),
        ("propose_plan", {"name": "X", "parts": _plan_parts(), **_LOOK}),
        ("propose_plan", {"name": "X", "parts": _plan_parts(), "accent": "rose", "glyph": "tickets"}),
    ], recorded)))
    apps = _Apps()
    context = _app_context(app_id="", app_summary={}, pieces=[], ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), apps=apps,
    ))
    await _run_leg(agent, context)
    assert any("already worn" in r and "rose" in r and "indigo" not in r.split("choose from:")[1] for r in recorded)
    assert apps.created_apps[0].accent == "rose"


async def test_build_plan_rides_the_pending_plan_state():

    agent, context = _proposed_context()
    await _run_leg(agent, context)

    pending, kind = app_run._waiting(context, AppAuthorInput())

    assert kind == "card"
    assert pending["build_plan"]["name"] == "Customer Complaints"
    assert "template_id" not in pending and "app_plan" not in pending


async def _approve_app(context: AgentContext, *, approved: bool = True, operations=None):

    agent, plan_context = _proposed_context()
    await _run_leg(agent, plan_context)
    pending = {
        "tool_call_id": "plan_call_1",
        "operations": [], "user_message": "build it",
        "build_plan": plan_context.agent_outputs["pending_build_plan"],
    }
    response = {"tool_call_id": "plan_call_1", "approved": approved,
                "operations": operations or []}
    return [event async for event in app_build.start_build(context, pending, response)]


async def test_build_it_queues_every_part_in_plan_order_and_creates_nothing_new():
    apps = RecordingApps()
    context = _app_context(app_id="app_new", pieces=[], app_summary={
        "id": "app_new", "name": "Customer Complaints", "description": "", "status": "draft",
    }, ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), apps=apps,
    ))

    await _approve_app(context)

    assert apps.created_apps == [], "the draft already exists from the proposal"
    # Every part is built as an automation, in order — the tracker's feed first.
    assert [(i["name"], i["status"]) for i in context.plan["items"]] == [
        ("Complaints", "todo"), ("Daily summary", "todo"),
    ]
    assert context.agent_outputs["plan_resolution"]["status"] == "answered"
    assert "taking shape" in _said(context)


async def test_declining_the_plan_archives_the_draft_it_was_shown_as():
    apps = RecordingApps()
    context = _app_context(app_id="app_new", pieces=[], app_summary={
        "id": "app_new", "name": "Customer Complaints", "description": "", "status": "draft",
    }, ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), apps=apps,
    ))

    await _approve_app(context, approved=False)

    assert apps.archived == ["app_new"], "nothing the person declined is left behind"
    assert context.agent_outputs["plan_resolution"]["status"] == "declined"
    assert context.plan is None


async def test_a_failed_draft_never_blocks_the_plan_card():
    # The draft is the PREVIEW of the plan. If it cannot be made, the plan is
    # still proposed — only the picture is missing — and nothing is bound.
    agent, context = _proposed_context(ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(),
        apps=RecordingApps(fail=True),
    ))

    await _run_leg(agent, context)

    assert plan_approval_from_outputs(context.agent_outputs, workflow_id="") is not None
    assert "created_app" not in context.agent_outputs and context.app_id == ""


# ── Phase 4: app-scope routing ──


def test_app_scope_chit_chat_is_a_routed_turn_not_a_classifier_reply():
    from repkate_backend.modules.conversation_service_v1.chat_engine.router import _is_general

    assert _is_general(AgentContext(intent_type="general_message")) is True
    assert _is_general(AgentContext(scope="app", intent_type="general_message")) is False


async def test_orchestrator_sends_app_scope_why_to_the_app_author_with_history():
    from repkate_backend.modules.conversation_service_v1.chat_engine.orchestrator import (
        Orchestrator,
    )

    seen: dict[str, Any] = {}

    class _Author:
        agent = SimpleNamespace(name="stub")

        def build_prompt(self, context, state):
            return "x"

        def apply_result(self, context, output):
            pass

    async def _fake_leg(target, context, state, *, carries_history=False, resume=None):
        seen["target"] = target
        seen["carries_history"] = carries_history
        if False:
            yield None

    import repkate_backend.modules.conversation_service_v1.agents.leg as leg_mod

    author = _Author()
    orchestrator = Orchestrator({"app_authoring": author, "information": _Author()})
    original_leg = leg_mod.stream_agent_leg
    leg_mod.stream_agent_leg = _fake_leg
    try:
        for intent in ("general_message", "information", "workflow_authoring"):
            seen.clear()
            context = AgentContext(scope="app", intent_type=intent)
            async for _ in orchestrator.run(context, None):
                pass
            assert seen["target"] is author, intent
            assert seen["carries_history"] is True, intent
        seen.clear()
        async for _ in orchestrator.run(AgentContext(scope="app", intent_type="execution"), None):
            pass
        assert not seen, "execution keeps its no-agent path"
        seen.clear()
        async for _ in orchestrator.run(AgentContext(intent_type="information"), None):
            pass
        assert seen["target"] is not author and seen["carries_history"] is False
    finally:
        leg_mod.stream_agent_leg = original_leg


async def test_app_receipt_states_existence_and_stages_without_status_words():
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([("get_app_state", {})], recorded)))
    context = _app_context(pieces=[], app_summary={
        "id": "app_1", "name": "Job Applications", "description": "", "status": "draft",
        "spec": {"entity": "Application", "stages": ["Applied", "Offer"], "intake": "manual"},
    })

    await _run_leg(agent, context)

    receipt = recorded[0]
    assert "EXISTS: 'Job Applications'" in receipt and "not switched on yet" in receipt
    assert "(draft)" not in receipt
    assert "Applied → Offer" in receipt
    assert "intake" not in receipt.lower() and "by hand" not in receipt, "no intake in receipts"


def test_a_composed_authors_question_waits_on_the_compose_brief():
    context = _app_context()
    context.agent_outputs["clarification"] = {"items": [{"key": "source", "question": "Where?"}]}
    context.agent_outputs["pending_compose"] = {
        "agent": "workflow_authoring", "tool": "apply_workflow_operations",
        "description": "every evening email me the open count",
    }
    waiting, kind = app_run._waiting(context, AppAuthorInput())
    assert kind == "question"
    assert waiting["description"].startswith("every evening")
    # A marker without a brief (a proposed plan) never waits on this path.
    context.agent_outputs["pending_compose"] = {"agent": "workflow_authoring", "tool": "x"}
    context.agent_outputs.pop("clarification")
    assert app_run._waiting(context, AppAuthorInput()) == (None, None)


def test_only_an_answer_reaches_the_composed_author_an_interjection_does_not():
    compose = {"description": "x", "options": ["Google Sheets", "Airtable"]}
    answers = AppAuthor.answers_question
    assert answers(compose, "Google Sheets")
    assert answers(compose, "google sheets please")
    assert answers(compose, "the second one")  # short, no "?"
    assert not answers(compose, "what parts does my app have now?")
    long = "Actually before that, can you explain how the reminders would be worded and when"
    assert not answers(compose, long)


def test_an_interjection_keeps_the_composed_question_open():
    context = _app_context()
    context.agent_outputs["result"] = {"text": "Your app has one part."}
    question = {"agent": "a", "tool": "t", "description": "d"}

    waiting, kind = app_run._waiting(context, AppAuthorInput(waiting=question))

    assert kind == "question" and waiting["description"] == "d"


async def test_a_failed_template_apply_keeps_the_card_pending_and_speaks_plainly():
    from repkate_backend.modules.conversation_service_v1.chat_engine import template_setup

    async def _rejecting_run(context, template_id, operations, *, dry_run):
        return SimpleNamespace(
            status="rejected",
            problems=[SimpleNamespace(
                message="transform.jsonata.apply declares no input field 'row'",
            )],
            workflow_id=None, version_id=None, workflow_json={},
        )

    original = template_setup._run
    template_setup._run = _rejecting_run  # type: ignore[assignment]
    try:
        context = _chat_context()
        pending = {"tool_call_id": "tpl_1", "template_id": "tpl_x", "operations": []}
        events = [e async for e in template_setup.resume_template_plan(
            context, pending, {"approved": True, "operations": []},
        )]
    finally:
        template_setup._run = original  # type: ignore[assignment]
    text = context.agent_outputs["result"]["text"]
    assert "declares no input field" not in text and "Nothing was saved" in text
    assert "plan_resolution" not in context.agent_outputs, "the card stays approvable"
    assert events


async def test_an_app_has_one_chat_and_reopening_resumes_it():
    """The app page's Edit button must land back in the conversation the user
    was having — live it spawned a fresh session per click, so every visit
    opened a blank thread beside the real one."""
    made: list[Any] = []
    existing: dict[str, Any] = {}

    class _Repo:
        async def get_app_session(self, account_id, user_id, app_id):
            return existing.get((account_id, user_id, app_id))

        async def create_session(self, row):
            made.append(row)
            existing[(row.account_id, row.user_id, row.app_id)] = row
            return row

    service = ConversationService(_Repo())  # type: ignore[arg-type]
    first = await service.get_or_create_app_session("u1", "a1", "app_1")
    assert first.scope == SessionScope.app and first.app_id == "app_1"

    again = await service.get_or_create_app_session("u1", "a1", "app_1")
    assert again is first, "the same chat comes back"
    assert len(made) == 1, "no second session was created"

    # A different app, and a different user, each get their own.
    await service.get_or_create_app_session("u1", "a1", "app_2")
    await service.get_or_create_app_session("u2", "a1", "app_1")
    assert len(made) == 3


async def test_chit_chat_never_gets_a_question_card():
    """An app session routes "hi" to the app author so a follow-up is answered
    in context — not so a greeting comes back as a form. Live, "hi" produced a
    card asking what the user wanted to organise."""
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model(
        [("ask_user", {
            "key": "topic", "question": "What would you like help organizing?",
            "options": ["Invoices", "Candidates"], "lead": "Hi!",
        })],
        recorded,
    )))
    context = _app_context(user_message="hi", app_summary={}, pieces=[])
    context.intent_type = "general_message"

    await _run_leg(agent, context)

    assert "clarification" not in context.agent_outputs, "no card on a greeting"
    assert recorded and "chit-chat" in recorded[0]


async def test_each_chained_part_starts_from_a_clean_slate():
    """Live, part 1's "saved this turn" receipt stayed on the context, so part
    2's apply tool answered "already saved". Each part's builder now also runs
    on a context of its own (`ChatPieceBuilder`), so no document can leak."""
    import repkate_backend.modules.conversation_service_v1.agents.leg as mod

    seen: list[Any] = []

    class _Author:
        agent = SimpleNamespace(name="stub")

        def build_prompt(self, context, state):
            return "x"

        def apply_result(self, context, output):
            pass

    async def _fake_leg(target, context, state, *, carries_history=False, resume=None):
        seen.append(context.agent_outputs.get("saved_workflow"))
        context.agent_outputs["pending_approval"] = [
            {"tool_call_id": "c2", "tool_name": "apply_workflow_operations",
             "args": {"operations": []}}
        ]
        if False:
            yield None

    context = _app_context(
        pieces=[{"id": "wf_1", "name": "Purchase order list", "description": "", "status": "ok"}],
        ports=AppAuthorPorts(workflow=_TemplatePort(), catalog=FakeCatalog()),
    )
    saved = {"workflow_id": "wf_1", "version_id": "v1", "name": "Purchase order list"}
    context.agent_outputs["saved_workflow"] = saved
    context.plan = todo.new_plan("Orders", [
        {"name": "Late order alert", "description": "WhatsApp me when one is late"},
        {"name": "Friday summary", "description": "email me open orders on Friday"},
    ])
    original = mod.stream_agent_leg
    mod.stream_agent_leg = _fake_leg
    try:
        async for _ in app_build.build_next_part(context, _Author(), go_ahead=True):
            pass
    finally:
        mod.stream_agent_leg = original

    assert seen == [None], "the next part's builder sees no previous save"
    assert context.agent_outputs["saved_workflow"] == saved, "the turn's save is still on record"
    assert "name it exactly that" in context.prompt_override
    assert "Build ONLY this part — 'Friday summary' come after it" in context.prompt_override, (
        "the builder is told the rest of the plan is NOT its job"
    )


async def test_a_section_without_a_home_for_its_records_is_refused_at_plan_time():
    """Where the records live is settled ONCE, on the plan — never by a part's
    builder asking "where should the list live?" mid-build."""
    parts = _plan_parts()
    parts[0].pop("keeps")
    recorded: list[str] = []
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "track complaints"}),
        ("propose_plan", {"name": "Customer Complaints", "parts": parts, **_LOOK}),
    ], recorded)))
    context = _app_context(app_id="", app_summary={}, pieces=[])

    await _run_leg(agent, context)

    assert "pending_approval" not in context.agent_outputs
    assert any("keeps" in r and "ask_user" in r for r in recorded), recorded


async def test_the_plan_settles_the_store_and_every_part_carries_it():
    agent, context = _proposed_context()
    await _run_leg(agent, context)
    plan = context.agent_outputs["pending_build_plan"]
    assert plan["keeps"] == "Airtable"
    assert [part["keeps"] for part in plan["parts"]] == ["Airtable", "Airtable"], (
        "the summary part is built against the same store as the tracker"
    )
    changes = context.agent_outputs["pending_preview"]["changes"]
    assert changes[0]["uses"] == ["WhatsApp", "Airtable"] and changes[0]["keeps"] == "Airtable"
    assert changes[0]["entity"] == "Complaint" and changes[1]["section"] is False


async def test_the_part_brief_states_the_store_and_compose_gets_the_facts_by_code():
    from repkate_backend.modules.conversation_service_v1.agents.app_author.build import _part_brief

    context = _app_context(pieces=[])
    context.plan = todo.new_plan("Complaints", [{"name": "Complaints"}, {"name": "Daily summary"}])
    brief = await _part_brief(context, {
        "name": "Complaints", "description": "track complaints",
        "keeps": "Airtable", "uses": ["WhatsApp", "Airtable"],
    })
    assert "kept in Airtable" in brief and "never ask where they live" in brief
    facts = context.agent_outputs["part_facts"]
    assert "kept in Airtable" in facts and "Build ONLY this part" in facts
    assert "find_ready_made" not in facts, "facts for the piece builder, not author steps"


# ── Continue building after a cut-short turn ──


def test_a_chat_from_before_the_plan_continues_from_its_checklist():
    context = AgentContext(
        scope="app",
        kind="workflow",
        metadata={
            "continue_build": {
                "parts": [
                    {"name": "Lead list", "does": "Keeps every lead", "uses": ["WhatsApp"],
                     "keeps": "Google Sheets", "section": "Leads"},
                    {"no_name": True},
                ]
            }
        },
    )
    parts = app_run._checklist_parts(context.metadata["continue_build"])
    assert parts == [{
        "name": "Lead list", "description": "Keeps every lead", "uses": ["WhatsApp"],
        "keeps": "Google Sheets", "section": "Leads",
    }]


def test_a_card_answer_is_never_read_as_continue_building():
    context = AgentContext(
        scope="app", kind="workflow",
        metadata={"continue_build": {"parts": [{"name": "X"}]}, "card_response": {"approved": True}},
    )
    assert app_adapter.intercept(context, ConversationState(), None) is None


# ── Phase 3: the plan composes each section's screen ──


class _RecipeApps(RecordingApps):
    """The recording fake plus the real recipe port, exactly as the service exposes it."""

    recipes_for = WorkflowAppService.recipes_for


def _desk_parts() -> list[dict]:
    parts = _plan_parts()
    parts[0].update({
        "columns": ["Customer", "Issue", "Assigned to"],
        "shape": "desk", "columns_set_by_person": ["Assigned to", "Status"],
        "stages_set_by": "person", "leads_with": "waiting on you",
        "buttons": [{"label": "Send today's summary now", "does": "run_part daily summary"}],
    })
    return parts


async def test_the_plan_composes_each_sections_screen_from_its_shape():
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "track complaints"}),
        ("propose_plan", {"name": "Customer Complaints", "parts": _desk_parts(), **_LOOK}),
    ], [])))
    context = _app_context(app_id="", app_summary={}, pieces=[], ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), apps=_RecipeApps(),
    ))

    await _run_leg(agent, context)

    spec = context.ports.apps.created_apps[0].sections[0].planned_spec
    layout = spec["layout"]
    root = [layout["elements"][c]["type"] for c in layout["elements"][layout["root"]]["children"]]
    assert root[0] == "Queue", root
    assert spec["sources"]["waiting"]["kind"] == "records" and spec["detail"]["history"] is True
    # Who changes what by hand rides the plan: on each column and on the stages.
    set_by = {c["name"]: c["set_by"] for c in spec["collection"]["columns"]}
    assert set_by["assigned_to"] == "person" and set_by["customer"] == "automation"
    assert spec["planned"]["stages_set_by"] == "person"
    assert spec["planned"]["parts"] == ["Complaints", "Daily summary"]
    # The author's button replaces the recipe's and runs the plan's part by its real name.
    buttons = [el for el in layout["elements"].values() if el["type"] == "Button"]
    assert [b["props"]["label"] for b in buttons] == ["Send today's summary now"]
    assert buttons[0]["on"]["press"]["params"]["part"] == "Daily summary"
    # A store plus a column people set means the person can add a row by hand.
    assert any(el["type"] == "Form" and el["props"]["fields"] == ["assigned_to"]
               for el in layout["elements"].values())


async def test_a_bad_shape_column_or_button_is_refused_loudly():
    recorded: list[str] = []
    bad_shape, bad_column, bad_button = _desk_parts(), _desk_parts(), _desk_parts()
    bad_shape[0]["shape"] = "kanban"
    bad_column[0]["columns_set_by_person"] = ["Owner"]
    bad_button[0]["buttons"] = [{"label": "Launch", "does": "launch"}]
    for bad in ([bad_shape, bad_column], [bad_button]):
        agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
            ("find_ready_made", {"description": "x"}),
            *(("propose_plan", {"name": "X", "parts": parts, **_LOOK}) for parts in bad),
            ("propose_plan", {"name": "X", "parts": _desk_parts(), **_LOOK}),
        ], recorded)))
        context = _app_context(app_id="", app_summary={}, pieces=[], ports=AppAuthorPorts(
            workflow=_TemplatePort(), catalog=FakeCatalog(), apps=_RecipeApps(),
        ))
        await _run_leg(agent, context)
        assert "pending_approval" in context.agent_outputs

    assert any("shape must be one of" in r for r in recorded)
    assert any("columns_set_by_person names ['Owner']" in r for r in recorded)
    assert any("does 'launch'" in r for r in recorded)


async def test_without_the_recipe_port_the_planned_spec_is_unchanged():
    agent = AppAuthoringAgent(FakeModelProvider(_scripted_model([
        ("find_ready_made", {"description": "track complaints"}),
        ("propose_plan", {"name": "Customer Complaints", "parts": _desk_parts(), **_LOOK}),
    ], [])))
    context = _app_context(app_id="", app_summary={}, pieces=[], ports=AppAuthorPorts(
        workflow=_TemplatePort(), catalog=FakeCatalog(), apps=RecordingApps(),
    ))

    await _run_leg(agent, context)

    spec = context.ports.apps.created_apps[0].sections[0].planned_spec
    assert spec.get("layout") is None and spec.get("sources") == {}
    assert "parts" not in spec["planned"]
    assert spec["planned"]["stages_set_by"] == "person"


# ── Links between parts (§7) ────────────────────────────────────────────────


def _parts() -> list[dict[str, object]]:
    return [
        {"name": "Customer list", "section": True, "entity": "Customer",
         "columns": ["Customer", "Phone"], "keeps": "Airtable"},
        {"name": "Complaints", "section": True, "entity": "Complaint",
         "columns": ["Issue", "Handler"], "keeps": "Airtable",
         "belongs_to": "Customer list", "does": "Files every complaint."},
    ]


def test_a_stable_store_links_on_the_record_itself_and_adds_no_column() -> None:
    from repkate_backend.modules.conversation_service_v1.agents.app_author.agent import (
        _link_parts,
    )

    parts = _parts()
    _link_parts(parts, stable=True)

    assert parts[0]["columns"] == ["Customer", "Phone"]
    assert parts[1]["columns"] == ["Issue", "Handler", "Customer id"]
    assert parts[1]["link"] == {"section": "Customer list", "field": "customer_id", "key": None}
    assert parts[0]["related"] == ["Complaints"]


def test_a_positional_store_gets_a_plain_id_column_on_the_parent() -> None:
    from repkate_backend.modules.conversation_service_v1.agents.app_author.agent import (
        _link_parts,
    )

    parts = _parts()
    _link_parts(parts, stable=False)

    assert parts[0]["columns"] == ["Customer", "Phone", "Customer id"]
    assert parts[1]["link"] == {
        "section": "Customer list", "field": "customer_id", "key": "customer_id"
    }
    # The child's builder is told, in business words, to fill it in.
    assert "customer id" in str(parts[1]["description"]).lower()


def test_a_link_to_a_part_that_keeps_no_records_is_simply_not_made() -> None:
    from repkate_backend.modules.conversation_service_v1.agents.app_author.agent import (
        _link_parts,
    )

    parts = [
        {"name": "Weekly summary", "section": False},
        {"name": "Complaints", "section": True, "entity": "Complaint",
         "columns": ["Issue"], "belongs_to": "Weekly summary"},
    ]
    _link_parts(parts, stable=False)

    assert "link" not in parts[1] and parts[1]["columns"] == ["Issue"]
