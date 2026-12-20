"""observe/act/extract on the Stagehand adapter (U5).

Response shapes here are NOT guessed — they mirror what the real local
Stagehand binary actually sent, captured live against a throwaway fake LLM
server that speaks OpenAI's Responses API (the real binary's protocol,
discovered by inspection): session start → navigate → observe → act (replaying
the observed candidate) → extract, all completed successfully end-to-end with
zero real API cost. These fakes pin that confirmed wire shape.

``ObservedAction`` is informational, never a restriction: ``act`` accepts a
free-text instruction (open, can target anything) OR a previously observed
candidate purely as an opt-in, cheaper replay — see contracts/execution.py.
"""

from __future__ import annotations

import asyncio
from typing import Any

from repkate_agent_browser.adapters.stagehand import StagehandExecutionAdapter
from repkate_agent_browser.adapters.stagehand.execution import _normalize_stagehand
from repkate_agent_browser.contracts import (
    AgentBrowserGoal,
    AgentSideEffectPolicy,
    BrowserExecutionMode,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
    ObservedAction,
)


def _session() -> BrowserSessionHandle:
    return BrowserSessionHandle(
        run_id="run_1",
        provider="stagehand-local",
        provider_session_id="stagehand:run_1",
        stagehand_session_id="sh_1",
        supported_strategies=(BrowserStrategy.PLAYWRIGHT, BrowserStrategy.STAGEHAND),
    )


def _policy(**overrides: Any) -> BrowserFallbackPolicy:
    return BrowserFallbackPolicy(
        mode=BrowserExecutionMode.STAGEHAND_ONLY,
        allowed_origins=("https://portal.test",),
        **overrides,
    )


def _goal(**overrides: Any) -> AgentBrowserGoal:
    fields: dict[str, Any] = {"instruction": "find the download button", **overrides}
    return AgentBrowserGoal(**fields)


_DOWNLOAD_BUTTON_CANDIDATE: dict[str, Any] = {
    "description": "the download button",
    "selector": "xpath=/html/button",
    "method": "click",
    "arguments": [],
}


class _RecordingClient:
    """Captures the exact kwargs the adapter sends, returns canned responses."""

    def __init__(self) -> None:
        self.calls: dict[str, dict[str, Any]] = {}
        self.observe_result: list[dict[str, Any]] = [_DOWNLOAD_BUTTON_CANDIDATE]
        self.act_result: dict[str, Any] = {
            "actionDescription": "the download button",
            "actions": [{"description": "the download button", "method": "click"}],
            "message": "Action [click] performed successfully",
            "success": True,
        }
        self.extract_result: dict[str, Any] = {"total": 42}
        self.sessions = self

    async def observe(self, **kwargs: Any) -> dict[str, Any]:
        self.calls["observe"] = kwargs
        return {"data": {"result": self.observe_result, "actionId": "a1"}, "success": True}

    async def act(self, **kwargs: Any) -> dict[str, Any]:
        self.calls["act"] = kwargs
        return {"data": {"result": self.act_result, "actionId": "a2"}, "success": True}

    async def extract(self, **kwargs: Any) -> dict[str, Any]:
        self.calls["extract"] = kwargs
        return {"data": {"result": self.extract_result, "actionId": "a3"}, "success": True}

    async def navigate(self, **kwargs: Any) -> None:
        self.calls["navigate"] = kwargs


class _Resolver:
    def __init__(self, client: _RecordingClient) -> None:
        self._client = client

    def resolve(self, session: BrowserSessionHandle) -> tuple[Any, str]:
        return self._client, "sh_1"


def _adapter(client: _RecordingClient) -> StagehandExecutionAdapter:
    return StagehandExecutionAdapter(resolver=_Resolver(client), model_name="openai/gpt-4o-mini")


def test_observe_returns_candidates_matching_real_wire_shape() -> None:
    async def scenario() -> None:
        client = _RecordingClient()
        adapter = _adapter(client)

        candidates = await adapter.observe(_session(), _goal(), _policy())

        assert candidates == (
            ObservedAction(
                description="the download button",
                selector="xpath=/html/button",
                method="click",
                arguments=(),
            ),
        )
        assert client.calls["observe"]["instruction"] == "find the download button"

    asyncio.run(scenario())


def test_observe_skips_malformed_candidates_without_failing() -> None:
    async def scenario() -> None:
        client = _RecordingClient()
        no_description = {
            "description": "", "selector": "xpath=/x", "method": "click", "arguments": [],
        }
        no_selector = {
            "description": "ok one", "selector": "", "method": "click", "arguments": [],
        }
        valid = {
            "description": "the real one",
            "selector": "xpath=/y",
            "method": "click",
            "arguments": [],
        }
        client.observe_result = [no_description, no_selector, valid]
        adapter = _adapter(client)

        candidates = await adapter.observe(_session(), _goal(), _policy())

        assert len(candidates) == 1
        assert candidates[0].description == "the real one"

    asyncio.run(scenario())


def test_act_with_fresh_instruction_is_fully_open_not_restricted_to_a_candidate() -> None:
    async def scenario() -> None:
        client = _RecordingClient()
        adapter = _adapter(client)

        result = await adapter.act(_session(), _goal(instruction="click anything green"), _policy())

        assert result.status == "completed"
        assert client.calls["act"]["input"] == "click anything green"

    asyncio.run(scenario())


def test_act_replay_sends_the_observed_candidate_as_an_action_object() -> None:
    async def scenario() -> None:
        client = _RecordingClient()
        adapter = _adapter(client)
        candidate = ObservedAction(
            description="the download button",
            selector="xpath=/html/button",
            method="click",
            arguments=(),
        )

        result = await adapter.act(_session(), _goal(), _policy(), replay=candidate)

        assert result.status == "completed"
        assert client.calls["act"]["input"] == {
            "description": "the download button",
            "selector": "xpath=/html/button",
            "method": "click",
            "arguments": [],
        }

    asyncio.run(scenario())


def test_act_blocks_forbidden_side_effect_without_calling_the_client() -> None:
    async def scenario() -> None:
        client = _RecordingClient()
        adapter = _adapter(client)

        result = await adapter.act(
            _session(),
            _goal(instruction="submit the return", side_effecting=True),
            _policy(side_effects=AgentSideEffectPolicy.FORBID),
        )

        assert result.status == "needs_attention"
        assert "act" not in client.calls  # the client was never called

    asyncio.run(scenario())


def test_extract_returns_the_schema_matching_data_as_outputs() -> None:
    async def scenario() -> None:
        client = _RecordingClient()
        adapter = _adapter(client)
        goal = _goal(
            instruction="get the total",
            output_schema={"type": "object", "properties": {"total": {"type": "number"}}},
        )

        result = await adapter.extract(_session(), goal, _policy())

        assert result.status == "completed"
        assert result.outputs == {"total": 42}
        assert client.calls["extract"]["schema"] == goal.output_schema

    asyncio.run(scenario())


def test_stagehand_normalization_fails_closed_without_success_status() -> None:
    result = _normalize_stagehand({"data": {"result": {"outputs": {"status": "unknown"}}}})

    assert result.status == "failed"
    assert result.failure_class is not None


def test_stagehand_normalization_fails_closed_on_invalid_output_schema() -> None:
    response = {"data": {"result": {"success": True, "outputs": {"total": "invalid"}}}}
    schema = {
        "type": "object",
        "properties": {"total": {"type": "number"}},
        "required": ["total"],
    }

    result = _normalize_stagehand(response, schema)

    assert result.status == "failed"
    assert "output_schema" in result.detail


def test_act_normalizes_client_exception_to_failed_result() -> None:
    async def scenario() -> None:
        class _BrokenClient(_RecordingClient):
            async def act(self, **kwargs: Any) -> dict[str, Any]:
                raise RuntimeError("stagehand server unreachable")

        adapter = StagehandExecutionAdapter(
            resolver=_Resolver(_BrokenClient()), model_name="openai/gpt-4o-mini"
        )

        result = await adapter.act(_session(), _goal(), _policy())

        assert result.status == "failed"
        assert "unreachable" in result.detail

    asyncio.run(scenario())


def test_extract_normalizes_client_exception_to_failed_result() -> None:
    async def scenario() -> None:
        class _BrokenClient(_RecordingClient):
            async def extract(self, **kwargs: Any) -> dict[str, Any]:
                raise RuntimeError("stagehand server unreachable")

        adapter = StagehandExecutionAdapter(
            resolver=_Resolver(_BrokenClient()), model_name="openai/gpt-4o-mini"
        )

        result = await adapter.extract(_session(), _goal(), _policy())

        assert result.status == "failed"
        assert "unreachable" in result.detail

    asyncio.run(scenario())
