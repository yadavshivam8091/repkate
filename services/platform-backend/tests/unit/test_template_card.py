"""A template's plan, without a chat session.

Opening a template directly and installing an app both show the same card chat
shows. The plan is deterministic — a pure function of the document — so a plain
GET can serve it and it is identical every time.

Also pins the answerable-error rule: deleting a step something else reads leaves
a mapping pointing at nothing, and that must arrive as a QUESTION on a saved
draft, not as a rejection. Rejecting it strands the user mid-edit with no way
forward; asking for the value again is the same act as any other blank.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.workflow_service.definition.operations_service import (
    TemplateNotFound,
    run_workflow_operations,
)
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    WorkflowOperationsRequest,
)
from repkate_backend.modules.workflow_service.definition.template_plan import (
    build_card,
    setup_plan,
)
from repkate_backend.modules.workflow_service.kinds import (
    WORKFLOW,
)

TEMPLATE_DOC: dict[str, Any] = {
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

CALLER = AuthClaims(user_id="u1", account_id="a1")


class _TemplatePort:
    async def get_template(self, template_id: str, account_id: str) -> dict | None:
        return {"workflowJson": TEMPLATE_DOC} if template_id == "tpl_gst" else None

    async def get_workflow(self, workflow_id, account_id, *, caller):
        return None


class _Catalog:
    """Validates clean unless seeded with errors."""

    def __init__(self, errors: list[Any] | None = None) -> None:
        self._errors = errors or []

    async def validate_workflow(self, document: dict[str, Any]) -> Any:
        return SimpleNamespace(errors=self._errors)

    async def get_action(self, capability_ref: str) -> None:
        return None

    async def schema_property(self, document, *, op_id: str, field: str) -> dict[str, Any]:
        return {"description": "Which message should this send?"}


def _error(code: str, op_id: str = "st_notify", where: str = "params.body") -> Any:
    return SimpleNamespace(code=code, op_id=op_id, where=where, message=f"{code} on {where}")


async def test_the_plan_is_the_template_transcribed_plus_its_blanks() -> None:
    operations, questions = setup_plan(TEMPLATE_DOC)

    # Every part of the template, so the wizard can walk it one section each.
    assert [op["op"] for op in operations] == [
        "add_trigger", "replace_step", "set_workflow_input", "set_workflow_input",
    ]
    # A default is a prefill, not a question; only a genuine blank is asked.
    assert [item.key for item in questions] == ["inputs.sheet_url"]
    assert questions[0].question == "Where should collected invoices be listed?"


async def test_the_same_plan_is_served_without_a_conversation() -> None:
    card = await build_card(
        "tpl_gst", caller=CALLER, workflow=_TemplatePort(), catalog=_Catalog()
    )

    assert card is not None
    operations, changes, missing = card
    # Identical to what chat's propose turn builds — the card cannot tell which
    # surface asked for it.
    assert operations == setup_plan(TEMPLATE_DOC)[0]
    assert [item.key for item in missing] == ["inputs.sheet_url"]
    # Summarised from the APPLIED document, exactly as chat does. The trigger
    # KEEPS the template's own id (`tr_monthly`) rather than deriving a new one
    # from its capability: steps reference a trigger by id, and re-declaring it
    # under a new name orphaned every one of them.
    assert [row["label"] for row in changes] == [
        "add_trigger: tr_monthly", "add_step: Collect invoices",
    ]


async def test_an_unknown_template_is_not_a_card() -> None:
    # The router turns this into a 404 — offering blanks to fill for a template
    # that does not exist would be a form nothing could ever save.
    with pytest.raises(TemplateNotFound):
        await build_card(
            "tpl_missing", caller=CALLER, workflow=_TemplatePort(), catalog=_Catalog()
        )


async def _apply(catalog: _Catalog) -> Any:
    return await run_workflow_operations(
        WorkflowOperationsRequest(
            template_id="tpl_gst", client_request_id="test_card_0001", dry_run=True,
        ),
        caller=CALLER, workflow=_TemplatePort(), catalog=catalog, kind=WORKFLOW,
    )


async def test_a_reference_to_a_deleted_step_is_asked_again_not_rejected() -> None:
    """The dry run already finds it (`unknown_step`); this makes it answerable.

    Deleting a step something downstream reads is a legitimate edit. The field
    that pointed at it simply needs a value again — the same question the user
    would get for any unfilled required input.
    """
    response = await _apply(_Catalog([_error("unknown_step")]))

    assert response.status == "preview"
    assert response.problems == []
    assert [item.key for item in response.missing] == ["st_notify.body"]
    # Worded by the capability's own schema, never the validator's prose.
    assert response.missing[0].question == "Which message should this send?"


async def test_a_genuine_plan_error_still_blocks_the_save() -> None:
    """Only codes a person can answer are soft. Wrong ordering is a plan bug —
    no value the user types fixes it, so it must still reject."""
    response = await _apply(_Catalog([_error("forward_ref")]))

    assert response.status == "rejected"
    assert [problem.code for problem in response.problems] == ["forward_ref"]
