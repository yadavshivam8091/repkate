"""apply_agent_operations — the agent grammar's applier, rule by rule.

The rules that matter here are the ones the model can get wrong twice: a tool
granted again, a rule left behind by a revoke, and an approval an author is not
allowed to switch off. Each is cheap to break and invisible afterwards, since
what the applier writes is exactly what the running agent is later handed.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from repkate_backend.modules.workflow_service.agentic_workflow.apply import (
    apply_agent_operations,
)
from repkate_backend.modules.workflow_service.agentic_workflow.operations import AgentOperation
from repkate_backend.modules.workflow_service.authoring import OperationsFailed
from repkate_backend.modules.workflow_service.catalog.entry import CapabilityCatalogEntry
from repkate_backend.modules.workflow_service.definition.schemas import AgentWorkflowJson
from repkate_backend.modules.workflow_service.kinds.agent_workflow import (
    blank as blank_agent_document,
)
from repkate_backend.modules.workflow_service.kinds.agent_workflow import derive_agent_facts
from repkate_backend.modules.workflow_service.orchestration.readiness import ReadinessChecker

_OPS = TypeAdapter(list[AgentOperation])
_GMAIL = "connector.gmail.send_email"
_SHEETS = "connector.google_sheets.append_row"


def _apply(document: dict[str, Any], raw_ops: list[dict[str, Any]]) -> dict[str, Any]:
    return apply_agent_operations(document, _OPS.validate_python(raw_ops))


def _granted(document: dict[str, Any]) -> dict[str, Any]:
    return _apply(document, [{"op": "grant_tool", "capability_ref": _GMAIL}])


def _tools(document: dict[str, Any]) -> list[dict[str, Any]]:
    return document["agent"]["tools"]


# ── set_instructions ─────────────────────────────────────────────────────────


def test_set_instructions_replaces_the_whole_text() -> None:
    document = _apply(blank_agent_document(), [
        {"op": "set_instructions", "instructions": "Answer refund questions."},
        {"op": "set_instructions", "instructions": "Answer shipping questions."},
    ])
    assert document["agent"]["instructions"] == "Answer shipping questions."


def test_empty_instructions_are_not_an_edit() -> None:
    """Blanking the brief is not something an operation can say by accident —
    the agent would still exist, with nothing to do."""
    with pytest.raises(ValidationError):
        _OPS.validate_python([{"op": "set_instructions", "instructions": ""}])


# ── grant_tool / revoke_tool ─────────────────────────────────────────────────


def test_granting_twice_updates_the_pin_and_never_duplicates() -> None:
    """Two entries for one capability reach the model as two identical tools."""
    document = _apply(blank_agent_document(), [
        {"op": "grant_tool", "capability_ref": _GMAIL, "pinned_input": {"cc": "a@x.com"}},
        {"op": "grant_tool", "capability_ref": _GMAIL, "pinned_input": {"cc": "b@x.com"}},
    ])
    assert [tool["capability_ref"] for tool in _tools(document)] == [_GMAIL]
    assert _tools(document)[0]["pinned_input"] == {"cc": "b@x.com"}


def test_re_granting_keeps_the_approval_already_demanded() -> None:
    """Pinning a value is an edit to the input, never a decision to stop asking."""
    document = _apply(_granted(blank_agent_document()), [
        {"op": "require_approval_for", "capability_ref": _GMAIL},
        {"op": "grant_tool", "capability_ref": _GMAIL, "pinned_input": {"cc": "a@x.com"}},
    ])
    assert _tools(document)[0]["requires_approval"] is True


def test_revoking_leaves_no_rule_behind_for_a_later_grant() -> None:
    """The approval rule lives ON the grant, so a revoke cannot orphan one that
    resurfaces — unexplained — the day the tool is granted again."""
    document = _apply(_granted(blank_agent_document()), [
        {"op": "require_approval_for", "capability_ref": _GMAIL},
        {"op": "revoke_tool", "capability_ref": _GMAIL},
        {"op": "grant_tool", "capability_ref": _GMAIL},
    ])
    assert _tools(document) == [
        {"capability_ref": _GMAIL, "name": None, "pinned_input": {}, "requires_approval": False}
    ]


def test_revoking_something_never_granted_names_the_operation() -> None:
    with pytest.raises(OperationsFailed) as exc:
        _apply(blank_agent_document(), [
            {"op": "set_instructions", "instructions": "Do the thing."},
            {"op": "revoke_tool", "capability_ref": _SHEETS},
        ])
    assert exc.value.failure.index == 1
    assert exc.value.failure.op == "revoke_tool"


# ── approvals ────────────────────────────────────────────────────────────────


def test_an_author_can_clear_the_requirement_they_added() -> None:
    document = _apply(_granted(blank_agent_document()), [
        {"op": "require_approval_for", "capability_ref": _GMAIL},
        {"op": "clear_approval_for", "capability_ref": _GMAIL},
    ])
    assert _tools(document)[0]["requires_approval"] is False


def test_approval_rules_need_a_tool_under_them() -> None:
    with pytest.raises(OperationsFailed):
        _apply(blank_agent_document(), [
            {"op": "require_approval_for", "capability_ref": _SHEETS},
        ])


@pytest.mark.asyncio
async def test_a_catalog_approval_comes_straight_back_after_clearing() -> None:
    """The rule the brief calls upward-only: an author may add an approval and
    may take their own away, but the capability's `safety` is re-derived at
    every save, so `clear_approval_for` can never turn that one off."""
    document = _apply(_granted(blank_agent_document()), [
        {"op": "clear_approval_for", "capability_ref": _GMAIL},
    ])
    assert _tools(document)[0]["requires_approval"] is False

    derived = await derive_agent_facts(document, _Catalog({_GMAIL: True}))
    assert derived["agent"]["tools"][0]["requires_approval"] is True


@pytest.mark.asyncio
async def test_a_safe_capability_is_left_as_the_author_wrote_it() -> None:
    document = _granted(blank_agent_document())
    derived = await derive_agent_facts(document, _Catalog({_GMAIL: False}))
    assert derived["agent"]["tools"][0]["requires_approval"] is False


# ── set_limits / set_output_shape / set_failure_policy ───────────────────────


def test_set_limits_is_partial() -> None:
    """"Give it more time" must not silently reset the spend cap."""
    document = _apply(blank_agent_document(), [
        {"op": "set_limits", "max_spend_usd": "2.50", "max_steps": 40},
        {"op": "set_limits", "deadline_sec": 60},
    ])
    limits = document["agent"]["limits"]
    # JSON-shaped, because this goes straight into the stored document.
    assert limits == {"max_spend_usd": "2.50", "max_steps": 40, "deadline_sec": 60}
    parsed = AgentWorkflowJson.model_validate(document).agent
    assert parsed.limits.max_spend_usd == Decimal("2.50")


def test_a_limit_batch_must_state_a_limit() -> None:
    with pytest.raises(ValidationError):
        _OPS.validate_python([{"op": "set_limits"}])


def test_approval_timeouts_shorter_than_a_minute_are_refused() -> None:
    """Anything shorter expires before a person can read the request."""
    with pytest.raises(ValidationError):
        _OPS.validate_python([{"op": "set_limits", "approval_timeout_sec": 30}])


def test_output_shape_and_failure_policy_are_whole_value_replacements() -> None:
    document = _apply(blank_agent_document(), [
        {"op": "set_output_shape", "output_schema": {"type": "object"}},
        {"op": "set_failure_policy", "on_ceiling": "complete_partial"},
    ])
    assert document["agent"]["output_schema"] == {"type": "object"}
    assert document["agent"]["failure_policy"] == {"on_ceiling": "complete_partial"}


def test_ask_is_not_an_authorable_failure_policy_yet() -> None:
    with pytest.raises(ValidationError):
        _OPS.validate_python([{"op": "set_failure_policy", "on_ceiling": "ask"}])


# ── the shared operations ────────────────────────────────────────────────────


def test_the_shared_operations_behave_exactly_as_they_do_for_a_workflow() -> None:
    document = _apply(blank_agent_document(), [
        {"op": "rename_workflow", "name": "Refund desk"},
        {"op": "declare_workflow_input", "name": "mailbox", "type": "string"},
        {"op": "set_workflow_input", "name": "mailbox", "value": "support@x.com"},
        {"op": "add_trigger", "capability_ref": "logic.schedule.cron",
         "input": {"cron_expression": "0 9 * * *", "timezone": "UTC"}},
    ])
    assert document["name"] == "Refund desk"
    assert document["inputs"][0]["default"] == "support@x.com"
    assert [t["capabilityRef"] for t in document["triggers"]] == ["logic.schedule.cron"]


def test_a_workflow_operation_is_not_accepted_by_the_agent_grammar() -> None:
    """The whole reason the two unions never share an endpoint."""
    with pytest.raises(ValidationError):
        _OPS.validate_python([
            {"op": "add_step", "capability_ref": "connector.slack.send_message"},
        ])


# ── readiness: the two agent-specific checks ─────────────────────────────────


@pytest.mark.asyncio
async def test_readiness_asks_for_instructions_and_a_time_to_run() -> None:
    document = _granted(blank_agent_document())
    result = await _check(document)
    assert [gap.key for gap in result.missing] == ["instructions", "trigger"]
    assert result.ready is False


@pytest.mark.asyncio
async def test_readiness_is_satisfied_once_both_are_answered() -> None:
    document = _apply(_granted(blank_agent_document()), [
        {"op": "set_instructions", "instructions": "Answer refund questions."},
        {"op": "add_trigger", "capability_ref": "logic.schedule.cron",
         "input": {"cron_expression": "0 9 * * *", "timezone": "UTC"}},
    ])
    result = await _check(document)
    assert result.missing == []
    assert result.ready is True


@pytest.mark.asyncio
async def test_a_granted_tool_is_a_capability_like_any_other() -> None:
    """Connections fall out of the one derivation — the tool's ref goes to the
    same `connection_requirements_for` a step's would."""
    catalog = _Catalog({_GMAIL: False})
    await _check(_granted(blank_agent_document()), catalog=catalog)
    # The granted tool, and nothing else: an agent workflow has no steps, so the
    # placeholder ref that used to appear here is gone with them.
    assert catalog.asked == {_GMAIL}


class _Catalog:
    """The catalog facts the agent path reads: one capability's `safety`, and the
    connections a set of refs implies."""

    def __init__(self, approvals: dict[str, bool]) -> None:
        self._approvals = approvals
        self.asked: set[str] = set()

    async def get_action(self, capability_ref: str) -> CapabilityCatalogEntry | None:
        if capability_ref not in self._approvals:
            return None
        return CapabilityCatalogEntry(
            capability_ref=capability_ref,
            version="1",
            provider=capability_ref.split(".")[1],
            action=capability_ref.split(".")[2],
            type="action",
            category="connector",
            connection="oauth2",
            connection_spec=None,
            display_name=capability_ref,
            icon_url=None,
            description="",
            safety={"requires_approval": self._approvals[capability_ref]},
        )

    async def connection_requirements_for(
        self, capability_refs: set[str]
    ) -> list[dict[str, object]]:
        self.asked = set(capability_refs)
        return []


class _Connections:
    async def assess_connections(
        self,
        account_id: str,
        provider_refs: set[str],
        workflow_id: str | None = None,
        additional_refs: set[str] | None = None,
    ) -> dict[str, Any]:
        return {}


async def _check(document: dict[str, Any], catalog: _Catalog | None = None) -> Any:
    checker = ReadinessChecker(
        _Connections(),  # type: ignore[arg-type]
        deploy_catalog=catalog or _Catalog({}),  # type: ignore[arg-type]
    )
    return await checker.check(AgentWorkflowJson.model_validate(document), "acct_1")
