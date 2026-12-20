"""Starting from a template is a document SOURCE, not a second authoring path.

An edit reads the user's draft; a session opened from a template reads the
template. Both hand the agent the same envelope, so everything downstream —
validate, clarify, apply, save — is one code path with one set of behaviour.

The tests that matter here are the precedence ones: once a draft exists it must
win permanently, or a save would be silently re-based on the template and lose
the user's answers.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.conversation_service_v1.runtime.state import ClaimedTurn


class _Port:
    """Records which loader ran, so precedence is observable."""

    def __init__(self, workflow: dict[str, Any] | None, template: dict[str, Any] | None) -> None:
        self._workflow, self._template = workflow, template
        self.calls: list[str] = []

    async def get_workflow(
        self, workflow_id: str, account_id: str, *, caller: Any
    ) -> dict[str, Any] | None:
        self.calls.append("workflow")
        return self._workflow

    async def get_template(self, template_id: str, account_id: str) -> dict[str, Any] | None:
        self.calls.append("template")
        return self._template


class _Auth:
    account_id = "acct_1"


DRAFT = {"id": "wf_1", "workflowJson": {"steps": [{"id": "from_draft"}]}}
TEMPLATE = {"id": "tpl_1", "workflowJson": {"steps": [{"id": "from_template"}]}}


async def _load(service: Any, claim: ClaimedTurn) -> dict[str, Any] | None:
    return await service._load_document(claim, _Auth())


def _service(port: Any) -> Any:
    from repkate_backend.modules.conversation_service_v1.services.conversation_service import (
        ConversationService,
    )

    service = ConversationService.__new__(ConversationService)
    service._workflow_port = port
    return service


@pytest.mark.asyncio
async def test_an_edit_reads_the_draft() -> None:
    port = _Port(DRAFT, TEMPLATE)

    doc = await _load(_service(port), ClaimedTurn(action="granted", workflow_id="wf_1"))

    assert doc == DRAFT
    assert port.calls == ["workflow"]


@pytest.mark.asyncio
async def test_a_template_session_reads_the_template() -> None:
    port = _Port(None, TEMPLATE)

    doc = await _load(
        _service(port), ClaimedTurn(action="granted", origin_template_id="tpl_1")
    )

    assert doc == TEMPLATE
    assert port.calls == ["template"]


@pytest.mark.asyncio
async def test_the_draft_wins_once_it_exists() -> None:
    """The decisive one.

    After the first save the session has both a workflow and the template it came
    from. Reading the template again would re-base the turn on the original and
    silently discard every answer the user has given.
    """
    port = _Port(DRAFT, TEMPLATE)

    doc = await _load(
        _service(port),
        ClaimedTurn(action="granted", workflow_id="wf_1", origin_template_id="tpl_1"),
    )

    assert doc == DRAFT
    assert port.calls == ["workflow"]  # template never consulted


@pytest.mark.asyncio
async def test_a_from_scratch_session_reads_nothing() -> None:
    """No document — the agent composes. Neither loader should run."""
    port = _Port(DRAFT, TEMPLATE)

    assert await _load(_service(port), ClaimedTurn(action="granted")) is None
    assert port.calls == []


@pytest.mark.asyncio
async def test_a_missing_template_is_not_a_crash() -> None:
    """A deleted or foreign template degrades to composing from scratch rather
    than failing the turn."""
    port = _Port(None, None)

    assert (
        await _load(_service(port), ClaimedTurn(action="granted", origin_template_id="gone"))
        is None
    )
