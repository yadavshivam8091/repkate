"""WorkflowAuthoringAgent: operations tool → dry-run validate → approval gate → save.

The agent's one mutation is the `apply_workflow_operations` tool, so the
load-bearing behaviour is the tool body's three-way split:

  * dry-run rejected  → ModelRetry (the model corrects itself), nothing saved,
    and the user never sees an approval pause for a bad batch
  * dry-run clean     → ApprovalRequired: the run ends as DeferredToolRequests,
    the preview is stashed for the card, and NOTHING is saved yet
  * approved (resume) → the real apply runs exactly once; denied saves nothing

Models are scripted with FunctionModel so the exact tool calls are ours.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic_ai import UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.tools import DeferredToolRequests, DeferredToolResults, ToolApproved, ToolDenied
from tests.fakes import FakeCatalog, FakeModelProvider, NullCapabilityPort

from repkate_backend.modules.conversation_service_v1.agents.authoring import (
    AuthorDeps,
    AuthorPorts,
)
from repkate_backend.modules.conversation_service_v1.agents.leg import stream_agent_leg
from repkate_backend.modules.conversation_service_v1.agents.workflow_author.agent import (  # noqa: E501
    WorkflowAuthoringAgent,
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
        {"id": "st_send_slack", "capabilityRef": "connector.slack.send_message",
         "input": {"message": "{{$.steps.st_read_email.output.body}}"}},
    ],
}

#: The batch every test proposes: add a Jira step wired off the email step.
OPS = [{
    "op": "add_step",
    "capability_ref": "connector.jira.create_issue",
    "name": "Create Jira",
    "input": {"summary": "{{$.steps.st_read_email.output.subject}}"},
}]


def _wants_text_answer(messages: list[ModelMessage]) -> str | None:
    """The scripted brain, shared by both model modes: a tool-return ends the
    conversation with text; anything else (re-)proposes the OPS batch."""
    last = messages[-1].parts[-1]
    if last.part_kind != "tool-return":
        return None
    content = str(getattr(last, "content", ""))
    return "Done — saved." if content.startswith("Saved") else "Okay, not saving that."


def _proposing_model(ops: list[dict] = OPS) -> FunctionModel:
    """Calls the apply tool with `ops`; answers plain text once the tool succeeds
    (or keeps proposing the same batch, which is how a retry test exhausts)."""

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if (text := _wants_text_answer(messages)) is not None:
            return ModelResponse(parts=[TextPart(text)])
        return ModelResponse(parts=[
            ToolCallPart(tool_name="apply_workflow_operations", args={"operations": ops})
        ])

    async def stream_respond(
        messages: list[ModelMessage], info: AgentInfo,
    ) -> AsyncIterator[Any]:
        if (text := _wants_text_answer(messages)) is not None:
            yield text
            return
        yield {
            0: DeltaToolCall(
                name="apply_workflow_operations",
                json_args=json.dumps({"operations": ops}),
            )
        }

    return FunctionModel(respond, stream_function=stream_respond)


class _RecordingPort:
    """Workflow port that serves the stored document and records writes."""

    def __init__(self, *, current: dict[str, Any] | None = None) -> None:
        self.current = current
        self.created: list[dict] = []
        self.updated: list[dict] = []

    async def get_workflow(self, workflow_id, account_id, *, caller):
        if self.current is None:
            return None
        return {"workflowJson": self.current, "draftVersionId": "v1"}

    async def get_template(self, template_id, account_id):
        return None

    async def create_draft(self, *, account_id, user_id, name, config, template_id=None):
        self.created.append({"name": name, "config": config})
        return SimpleNamespace(id="workflow_new", name=name, draft_version_id="v2")

    async def update_config(self, *, account_id, workflow_id, config, status=None):
        self.updated.append({"workflow_id": workflow_id, "config": config})
        return SimpleNamespace(id=workflow_id, name="Email to Slack", draft_version_id="v2")

    async def list_workflows(self, account_id, **kw):
        return None

    async def validate_workflow(self, workflow_json):
        return []


def _hard_error() -> Any:
    return SimpleNamespace(
        code="unknown_capability", op_id="create_issue", where="capabilityRef",
        message="capability 'connector.jira.create_issue' not found",
    )


def _soft_error() -> Any:
    return SimpleNamespace(
        code="required_missing", op_id="create_issue", where="params.project",
        message="required input field 'project' has no mapping",
    )


class _NullPort(NullCapabilityPort):
    #: Providers the ask_user option check can resolve, keyed by lowercase name.
    KNOWN = {"shopify": "Shopify", "flipkart": "Flipkart", "meesho": "Meesho",
             "gmail": "Gmail", "whatsapp": "WhatsApp"}

    async def search_providers(self, query):
        hit = self.KNOWN.get(query.strip().lower())
        return [{"provider": hit.lower(), "display_name": hit}] if hit else []


def _context(port: _RecordingPort, catalog: FakeCatalog, *, workflow_id: str = "") -> AuthorDeps:
    """What the author itself runs on — its own deps, no chat context."""
    return AuthorDeps(
        auth=AuthClaims(user_id="u1", account_id="a1"),
        conversation_id="s1",
        message_id="message_test_001",
        workflow_id=workflow_id,
        draft_version_id="v1" if workflow_id else "",
        user_message="create a jira ticket from client emails",
        workflow_json=port.current or {},
        ports=AuthorPorts(capability=_NullPort(), workflow=port, catalog=catalog),
    )


def _chat_context(
    port: _RecordingPort, catalog: FakeCatalog, *, workflow_id: str = "",
) -> AgentContext:
    """The chat's own turn context, for the full-turn paths."""
    return AgentContext(
        auth=AuthClaims(user_id="u1", account_id="a1"),
        conversation_id="s1",
        message_id="message_test_001",
        workflow_id=workflow_id,
        draft_version_id="v1" if workflow_id else "",
        user_message="create a jira ticket from client emails",
        workflow_json=port.current or {},
        ports=ToolPorts(capability=_NullPort(), workflow=port, catalog=catalog),
    )


async def _run_leg(agent: WorkflowAuthoringAgent, context: AgentContext) -> None:
    async for _ in stream_agent_leg(agent, context, None):
        pass


async def test_clean_batch_pauses_for_approval_and_saves_nothing() -> None:
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    context = _context(port, FakeCatalog(), workflow_id="workflow_1")

    await _run_leg(agent, context)

    assert port.updated == [] and port.created == [], "nothing saves before approval"
    pending = context.agent_outputs["pending_approval"]
    assert pending[0]["tool_name"] == "apply_workflow_operations"
    preview = context.agent_outputs["pending_preview"]
    assert [c["op"] for c in preview["changes"]] == ["add_step"]
    # The dry-run preview really applied the ops in memory: the new step is there.
    assert [s["id"] for s in preview["workflow_json"]["steps"]] == [
        "st_read_email", "st_send_slack", "create_issue",
    ]


async def test_paused_leg_yields_a_plan_approval_card_for_event_and_part() -> None:
    """The card is built once (`interactions.py`) and serialized twice — the live
    event and the persisted part must carry the same body."""
    from repkate_backend.modules.conversation_service_v1.chat_engine.interactions import (
        plan_approval_from_outputs,
    )

    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    context = _context(port, FakeCatalog([_soft_error()]), workflow_id="workflow_1")

    await _run_leg(agent, context)

    card = plan_approval_from_outputs(context.agent_outputs)
    assert card is not None
    value = card.event_value()
    assert value["kind"] == "plan_approval"
    assert value["tool_call_id"], "the resume must have a call id to answer"
    assert value["operations"] == OPS, "approve-with-edits sends these back"
    assert [c["op"] for c in value["changes"]] == ["add_step"]
    assert [m["key"] for m in value["missing"]] == ["create_issue.project"]
    part = card.message_part()
    assert part["status"] == "pending" and part["interaction"] == value


async def test_soft_missing_values_still_pause_with_the_questions() -> None:
    """required_missing never blocks the plan — it becomes the card's questions."""
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    context = _context(port, FakeCatalog([_soft_error()]), workflow_id="workflow_1")

    await _run_leg(agent, context)

    assert port.updated == []
    missing = context.agent_outputs["pending_preview"]["missing"]
    assert [item["key"] for item in missing] == ["create_issue.project"]
    assert missing[0]["section"] == "create_issue"


async def test_hard_rejection_is_model_retry_and_never_pauses() -> None:
    """A bad batch goes back to the model, not to the user."""
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    context = _context(port, FakeCatalog([_hard_error()]), workflow_id="workflow_1")

    with pytest.raises(UnexpectedModelBehavior, match="retries"):
        await _run_leg(agent, context)

    assert port.updated == [] and port.created == []
    assert "pending_approval" not in context.agent_outputs


async def test_rejection_tells_the_model_which_ids_exist_and_that_triggers_do_not() -> None:
    """A bad reference must come back as a CORRECTION, not just a complaint.

    Live failure: the model referenced the TRIGGER's id, got only "references a
    step that does not exist", guessed twice more, and exhausted the retries. The
    retry now carries the real step ids and the rule that triggers aren't among
    them — the model is told what to do, not just that it was wrong.
    """
    doc = {
        **BASE_DOC,
        "triggers": [
            {"id": "slack_new_message",
             "capabilityRef": "connector.slack.new_message", "input": {}},
        ],
    }
    port = _RecordingPort(current=doc)
    seen: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.extend(
            str(part.content)
            for message in messages
            for part in message.parts
            if part.part_kind == "retry-prompt"
        )
        return ModelResponse(parts=[
            ToolCallPart(tool_name="apply_workflow_operations", args={"operations": OPS})
        ])

    agent = WorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(port, FakeCatalog([_hard_error()]), workflow_id="workflow_1")

    with pytest.raises(UnexpectedModelBehavior):
        await agent.agent.run(context.user_message, deps=context)

    retry = "\n".join(seen)
    assert "st_read_email" in retry and "st_send_slack" in retry, "real step ids"
    assert "slack_new_message" in retry and "NOT referenceable" in retry, "trigger rule"


async def test_ask_user_batches_questions_and_saves_nothing() -> None:
    """A structural unknown ("my orders" — which app?) becomes ONE clarification
    card with real options, not a guessed provider: the tool stashes the items,
    the turn ends in text, and nothing is written or paused."""

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        if last.part_kind == "tool-return":
            return ModelResponse(parts=[TextPart("Tell me where your orders live.")])
        return ModelResponse(parts=[ToolCallPart(
            tool_name="ask_user",
            args={"questions": [
                {"key": "orders_source", "question": "Where do your orders live?",
                 "options": ["Shopify", "Flipkart", "Meesho"]},
                {"key": "summary_to", "question": "Where should the summary go?",
                 "options": ["Gmail", "WhatsApp"]},
            ]},
        )])

    port = _RecordingPort(current=None)
    agent = WorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(port, FakeCatalog())

    result = await agent.agent.run(context.user_message, deps=context)
    agent.apply_result(context, result.output)

    assert port.created == [] and port.updated == [], "asking must not write"
    assert "pending_approval" not in context.agent_outputs, "asking is not a pause"
    items = context.agent_outputs["clarification"]["items"]
    assert [item.key for item in items] == ["orders_source", "summary_to"]
    # Chips + type-your-own: the option we didn't list stays answerable.
    assert all(item.input_type == "combobox" for item in items)
    assert items[0].options == ["Shopify", "Flipkart", "Meesho"]
    assert context.agent_outputs["result"]["text"].startswith("Tell me")


async def test_ask_user_rejects_value_questions_and_invented_options() -> None:
    """Options must BE catalog providers. A value dressed up as a choice
    ("your work email" / "your personal email") and an invented capability
    ("Use Eden AI…") both fail the check; the retry names them, and the model
    recovers by asking a REAL capability question."""
    calls: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        if last.part_kind == "retry-prompt":
            calls.append(str(last.content))
            return ModelResponse(parts=[ToolCallPart(
                tool_name="ask_user",
                args={"questions": [
                    {"key": "orders_source", "question": "Where do your orders live?",
                     "options": ["Shopify", "Meesho"]},
                ]},
            )])
        if last.part_kind == "tool-return":
            return ModelResponse(parts=[TextPart("Where do your orders live?")])
        return ModelResponse(parts=[ToolCallPart(
            tool_name="ask_user",
            args={"questions": [
                {"key": "recipient_email", "question": "Recipient email?",
                 "options": ["your work email", "your personal email"]},
                {"key": "summary_method", "question": "How to summarise?",
                 "options": ["Use Eden AI to summarize", "No AI"]},
            ]},
        )])

    port = _RecordingPort(current=None)
    agent = WorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(port, FakeCatalog())

    result = await agent.agent.run(context.user_message, deps=context)
    agent.apply_result(context, result.output)

    assert calls and "not catalog providers" in calls[0]
    assert "your work email" in calls[0] and "Use Eden AI" in calls[0]
    # The recovered ask is what reaches the user.
    items = context.agent_outputs["clarification"]["items"]
    assert [item.key for item in items] == ["orders_source"]
    assert items[0].options == ["Shopify", "Meesho"]


async def test_approved_resume_saves_exactly_once() -> None:
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    context = _context(port, FakeCatalog(), workflow_id="workflow_1")

    first = await agent.agent.run(context.user_message, deps=context)
    assert isinstance(first.output, DeferredToolRequests)
    call_id = first.output.approvals[0].tool_call_id

    second = await agent.agent.run(
        message_history=first.all_messages(),
        deferred_tool_results=DeferredToolResults(approvals={call_id: ToolApproved()}),
        deps=context,
    )

    assert len(port.updated) == 1, "approval runs the real apply exactly once"
    saved = port.updated[0]["config"]["workflowJson"]
    assert [s["id"] for s in saved["steps"]] == ["st_read_email", "st_send_slack", "create_issue"]
    assert context.agent_outputs["saved_workflow"]["workflow_id"] == "workflow_1"
    assert isinstance(second.output, str)


class _CatalogRejectingBogusRef(FakeCatalog):
    """Clean for the original proposal; rejects only the specific bad ref the
    resume test substitutes — a real catalog would reject it too, statically."""

    async def validate_workflow(self, document: Any) -> Any:
        for step in document.get("steps", []):
            if step.get("capabilityRef") == "connector.nonexistent.thing":
                return SimpleNamespace(errors=[_hard_error()])
        return SimpleNamespace(errors=[])


async def test_approved_edit_that_fails_validation_reports_honestly() -> None:
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    context = _context(port, _CatalogRejectingBogusRef(), workflow_id="workflow_1")

    first = await agent.agent.run(context.user_message, deps=context)
    call_id = first.output.approvals[0].tool_call_id

    broken = [{**OPS[0], "capability_ref": "connector.nonexistent.thing"}]
    second = await agent.agent.run(
        message_history=[
            *first.all_messages()[:-1],
            ModelResponse(parts=[ToolCallPart(
                tool_name="apply_workflow_operations", args={"operations": broken},
                tool_call_id=call_id,
            )]),
        ],
        deferred_tool_results=DeferredToolResults(approvals={call_id: ToolApproved()}),
        deps=context,
    )

    assert port.updated == [] and port.created == [], "a bad approved edit saves nothing"
    tool_return = next(
        str(part.content)
        for message in second.all_messages()
        for part in message.parts
        if part.part_kind == "tool-return"
    )
    assert "Couldn't apply" in tool_return
    assert "pending_approval" not in context.agent_outputs, "must not loop into a fresh card"


async def test_denied_resume_saves_nothing() -> None:
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    context = _context(port, FakeCatalog(), workflow_id="workflow_1")

    first = await agent.agent.run(context.user_message, deps=context)
    call_id = first.output.approvals[0].tool_call_id

    await agent.agent.run(
        message_history=first.all_messages(),
        deferred_tool_results=DeferredToolResults(
            approvals={call_id: ToolDenied("user cancelled")}
        ),
        deps=context,
    )

    assert port.updated == [] and port.created == []
    assert "saved_workflow" not in context.agent_outputs


def _run_input() -> Any:
    from ag_ui.core import RunAgentInput

    return RunAgentInput(
        thread_id="t1", run_id="r1", state=None, messages=[], tools=[],
        context=[], forwarded_props=None,
    )


def _waiting_state(call_id: str = "call_001") -> Any:
    from repkate_backend.modules.conversation_service_v1.runtime.state import (
        ConversationState,
    )

    state = ConversationState()
    state.set_waiting(accumulated={"pending_plan": {
        "tool_call_id": call_id,
        "operations": OPS,
        "user_message": "create a jira ticket from client emails",
    }})
    return state


async def _drive_turn(context: AgentContext, state: Any, agent: WorkflowAuthoringAgent) -> None:
    from repkate_backend.modules.conversation_service_v1.chat_engine.chat_runtime import (
        _turn_events,
    )
    from repkate_backend.modules.conversation_service_v1.chat_engine.orchestrator import (  # noqa: E501
        Orchestrator,
    )

    orchestrator = Orchestrator({"workflow_authoring": agent})
    dummy_intent = object()  # the resume branch never touches the intent agent
    async for _ in _turn_events(context, state, dummy_intent, orchestrator):
        pass


async def test_card_approve_resumes_and_saves_with_edited_operations() -> None:
    """The full turn-2: `card_response` in metadata + pending_plan in state →
    no intent leg, ToolApproved(override_args) carries the card's answers, the
    tool saves, and the card is marked answered.

    The APPROVED batch is the source of truth: what the user signed off is what
    gets applied, verbatim. It arrives whole rather than as edits against the
    server's copy, so there is one object and no reconciliation.
    """
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    edited = [{**OPS[0], "input": {**OPS[0]["input"], "project": "ENG"}}]
    context = _chat_context(port, FakeCatalog(), workflow_id="workflow_1")
    context.metadata = {"card_response": {
        "tool_call_id": "call_001", "approved": True, "operations": edited,
    }}

    await _drive_turn(context, _waiting_state("call_001"), agent)

    assert len(port.updated) == 1, "approval must run the real save exactly once"
    saved = port.updated[0]["config"]["workflowJson"]
    assert saved["steps"][2]["input"]["project"] == "ENG", "card answers reached the save"
    resolution = context.agent_outputs["plan_resolution"]
    assert resolution["tool_call_id"] == "call_001"
    assert resolution["status"] == "answered"
    # The ANSWERED batch rides along, so the persisted card can show the
    # values the user actually approved instead of the pre-answer blanks.
    assert resolution["operations"][0]["input"]["project"] == "ENG"


async def test_card_deny_resumes_without_saving() -> None:
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model()))
    context = _chat_context(port, FakeCatalog(), workflow_id="workflow_1")
    context.metadata = {"card_response": {"tool_call_id": "call_001", "approved": False}}
    state = _waiting_state("call_001")

    await _drive_turn(context, state, agent)

    assert port.updated == [] and port.created == []
    assert context.agent_outputs["plan_resolution"]["status"] == "declined"
    assert state.is_idle(), "a declined plan leaves nothing pending"


def test_stale_card_response_is_ignored() -> None:
    from repkate_backend.modules.conversation_service_v1.chat_engine.router import _resume_request

    context = AgentContext(user_message="use #eng")
    context.metadata = {"card_response": {"tool_call_id": "call_OLD", "approved": True}}
    assert _resume_request(context, _waiting_state("call_NEW")) is None


def test_interjection_keeps_the_pending_plan() -> None:
    """"wait, what does this do?" mid-card: the info turn answers, the plan (and
    therefore the card) stays exactly as it was — still answerable."""
    from repkate_backend.modules.conversation_service_v1.chat_engine.outcome import apply_transition

    state = _waiting_state("call_001")
    context = AgentContext(user_message="what does this do?")
    context.intent_type = "information"
    context.intent_summary = {"ready": True}

    apply_transition(state, context)

    assert state.is_waiting()
    assert state.accumulated_intent["pending_plan"]["tool_call_id"] == "call_001"


async def test_trigger_authoring_saves_into_triggers_not_steps() -> None:
    """add_trigger rides the same propose→approve path and lands in `triggers[]`
    — manual/schedule/polling/webhook are all just a capability_ref there."""
    trigger_ops = [
        {"op": "add_trigger", "capability_ref": "connector.gmail.new_email",
         "input": {"query": "from:client"}},
        OPS[0],
    ]

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if (text := _wants_text_answer(messages)) is not None:
            return ModelResponse(parts=[TextPart(text)])
        return ModelResponse(parts=[
            ToolCallPart(tool_name="apply_workflow_operations", args={"operations": trigger_ops})
        ])

    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(port, FakeCatalog(), workflow_id="workflow_1")

    first = await agent.agent.run(context.user_message, deps=context)
    call_id = first.output.approvals[0].tool_call_id
    await agent.agent.run(
        message_history=first.all_messages(),
        deferred_tool_results=DeferredToolResults(approvals={call_id: ToolApproved()}),
        deps=context,
    )

    saved = port.updated[0]["config"]["workflowJson"]
    assert [t["capabilityRef"] for t in saved["triggers"]] == ["connector.gmail.new_email"]
    assert "new_email" not in [s["id"] for s in saved["steps"]], "a trigger is never a step"


async def test_create_from_blank_saves_a_new_draft_on_approval() -> None:
    port = _RecordingPort(current=None)
    # A create must name the workflow (the guard sends an unnamed batch back).
    named = [{"op": "rename_workflow", "name": "Jira filer"}, *OPS]
    agent = WorkflowAuthoringAgent(FakeModelProvider(_proposing_model(named)))
    context = _context(port, FakeCatalog())  # no workflow_id → create

    first = await agent.agent.run(context.user_message, deps=context)
    call_id = first.output.approvals[0].tool_call_id
    await agent.agent.run(
        message_history=first.all_messages(),
        deferred_tool_results=DeferredToolResults(approvals={call_id: ToolApproved()}),
        deps=context,
    )

    assert len(port.created) == 1 and port.updated == []
    saved = port.created[0]["config"]["workflowJson"]
    # Identity is code's (apply_identity), never the model's.
    assert saved["workflowId"] != "email_to_slack" or saved["version"] == "1.0"
    assert context.agent_outputs["saved_workflow"]["workflow_id"] == "workflow_new"
    assert context.workflow_id == "workflow_new"


# ── Post-save reply shape and the assistant's name: enforced, not hoped for ──


def _listy_then_brief_model() -> FunctionModel:
    """Proposes OPS; after the save answers with a settings list first, and
    with one plain sentence only once the validator pushes back."""
    LISTY = (
        "Saved the draft:\n- **Schedule:** every Monday\n- **Action:** email you"
        "\n\nPlease provide:\n1. Sheet ID"
    )
    BRIEF = "Every Monday it will read your sheet and email you a short summary."

    def answer(messages: list[ModelMessage]) -> str | None:
        last = messages[-1].parts[-1]
        if last.part_kind == "retry-prompt":
            return BRIEF
        content = str(getattr(last, "content", ""))
        if last.part_kind == "tool-return" and content.startswith("Saved"):
            return LISTY
        return None

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if (text := answer(messages)) is not None:
            return ModelResponse(parts=[TextPart(text)])
        return ModelResponse(parts=[
            ToolCallPart(tool_name="apply_workflow_operations", args={"operations": OPS})
        ])

    async def stream_respond(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[Any]:
        if (text := answer(messages)) is not None:
            yield text
            return
        yield {0: DeltaToolCall(
            name="apply_workflow_operations", json_args=json.dumps({"operations": OPS}),
        )}

    return FunctionModel(respond, stream_function=stream_respond)


async def test_post_save_reply_that_reads_like_a_settings_list_is_retried_into_a_sentence() -> None:
    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(_listy_then_brief_model()))
    context = _context(port, FakeCatalog(), workflow_id="workflow_1")

    first = await agent.agent.run(context.user_message, deps=context)
    call_id = first.output.approvals[0].tool_call_id
    second = await agent.agent.run(
        message_history=first.all_messages(),
        deferred_tool_results=DeferredToolResults(approvals={call_id: ToolApproved()}),
        deps=context,
    )

    assert len(port.updated) == 1, "the retry is about the reply, never a second save"
    assert second.output == "Every Monday it will read your sheet and email you a short summary."
    retries = [p for m in second.all_messages() for p in m.parts if p.part_kind == "retry-prompt"]
    assert len(retries) == 1 and "no bullets" in str(retries[0].content)


async def test_new_assistant_without_a_name_is_sent_back_for_one() -> None:
    from repkate_backend.modules.conversation_service_v1.agents.agent_author.agent import (  # noqa: E501
        AgentWorkflowAuthoringAgent,
    )

    seen: list[str] = []
    batch = [{"op": "set_instructions", "instructions": "You handle refund requests."}]

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        if last.part_kind == "retry-prompt":
            seen.append(str(last.content))
            return ModelResponse(parts=[TextPart("ok")])
        return ModelResponse(parts=[
            ToolCallPart(tool_name="apply_agent_operations", args={"operations": batch})
        ])

    agent = AgentWorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(_RecordingPort(current=None), FakeCatalog())  # no workflow yet: a create

    await agent.agent.run("set up a refund assistant", deps=context)

    assert len(seen) == 1 and "rename_workflow" in seen[0]
    assert "pending_preview" not in context.agent_outputs, "the batch never reached the dry-run"


async def test_third_party_model_vendor_steps_are_sent_back_for_a_platform_agent() -> None:
    seen: list[str] = []
    batch = [{
        "op": "add_step", "capability_ref": "connector.mistral_ai.create_chat_completion",
        "name": "Classify reply", "input": {},
    }]

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        if last.part_kind == "retry-prompt":
            seen.append(str(last.content))
            return ModelResponse(parts=[TextPart("ok")])
        return ModelResponse(parts=[
            ToolCallPart(tool_name="apply_workflow_operations", args={"operations": batch})
        ])

    class _VendorAwarePort:
        async def is_model_vendor_ref(self, capability_ref: str) -> bool:
            return capability_ref.startswith("connector.mistral_ai.")

    agent = WorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(_RecordingPort(current=BASE_DOC), FakeCatalog(), workflow_id="workflow_1")
    context.ports.capability = _VendorAwarePort()  # type: ignore[union-attr]

    await agent.agent.run("classify replies with AI", deps=context)

    assert len(seen) == 1 and "mistral_ai" in seen[0] and "agent.*" in seen[0]
    assert "pending_preview" not in context.agent_outputs, "never reached the dry-run"


async def test_a_second_proposal_after_the_save_is_refused_not_paused() -> None:
    """Approve saves; if the model then calls the apply tool again in the same
    turn, it gets a receipt — never a second pending card."""
    seen: list[str] = []
    calls = {"n": 0}

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        if last.part_kind == "tool-return":
            content = str(getattr(last, "content", ""))
            seen.append(content)
            if content.startswith("Saved") and calls["n"] == 0:
                calls["n"] += 1  # the live regression: propose again right after saving
                return ModelResponse(parts=[
                    ToolCallPart(tool_name="apply_workflow_operations", args={"operations": OPS})
                ])
            return ModelResponse(parts=[TextPart("It will file the issue for you.")])
        return ModelResponse(parts=[
            ToolCallPart(tool_name="apply_workflow_operations", args={"operations": OPS})
        ])

    port = _RecordingPort(current=BASE_DOC)
    agent = WorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(port, FakeCatalog(), workflow_id="workflow_1")
    first = await agent.agent.run(context.user_message, deps=context)
    call_id = first.output.approvals[0].tool_call_id
    second = await agent.agent.run(
        message_history=first.all_messages(),
        deferred_tool_results=DeferredToolResults(approvals={call_id: ToolApproved()}),
        deps=context,
    )

    assert len(port.updated) == 1
    assert any(r.startswith("Already saved this turn") for r in seen)
    assert isinstance(second.output, str), "the turn ends in a sentence, not a second pause"
    assert "pending_approval" not in context.agent_outputs


async def test_a_new_workflow_without_a_name_is_sent_back_for_one() -> None:
    seen: list[str] = []
    batch = [{"op": "add_step", "capability_ref": "connector.gmail.send_email", "input": {}}]

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        if last.part_kind == "retry-prompt":
            seen.append(str(last.content))
            return ModelResponse(parts=[TextPart("ok")])
        return ModelResponse(parts=[
            ToolCallPart(tool_name="apply_workflow_operations", args={"operations": batch})
        ])

    agent = WorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(_RecordingPort(current=None), FakeCatalog())  # a create
    await agent.agent.run("email me", deps=context)
    assert len(seen) == 1 and "rename_workflow" in seen[0]
    assert "pending_preview" not in context.agent_outputs


async def test_an_app_conversation_gets_one_question_per_turn() -> None:
    seen: list[str] = []
    two = [
        {"key": "a", "question": "Where are the invoices?", "options": ["Slack", "Gmail"]},
        {"key": "b", "question": "Where to flag?", "options": ["Slack", "Gmail"]},
    ]

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        if last.part_kind == "retry-prompt":
            seen.append(str(last.content))
            return ModelResponse(parts=[TextPart("ok")])
        return ModelResponse(parts=[ToolCallPart(tool_name="ask_user", args={"questions": two})])

    agent = WorkflowAuthoringAgent(FakeModelProvider(FunctionModel(respond)))
    context = _context(_RecordingPort(current=None), FakeCatalog())
    context.one_question_per_turn = True
    await agent.agent.run("chase overdue invoices", deps=context)
    assert len(seen) == 1 and "one question at a time" in seen[0]
    assert "clarification" not in context.agent_outputs
