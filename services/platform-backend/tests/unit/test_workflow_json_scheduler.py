"""WorkflowJson `scheduler` key: round-trip, absent→None, extra-forbid intact."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from repkate_backend.modules.workflow_service.definition.schemas import (
    WorkflowJson,
    WorkflowScheduler,
)

_BASE = {
    "schemaVersion": "workflow.v1",
    "workflowId": "wf",
    "version": "1.0.0",
    "steps": [
        {
            "id": "login",
            "kind": "browser",
            "substeps": [{"id": "login", "type": "browser.ensure_login", "portal": "gst"}],
        }
    ],
}


def test_scheduler_absent_defaults_to_none() -> None:
    wf = WorkflowJson.model_validate(_BASE)
    assert wf.scheduler is None


def test_scheduler_round_trips_by_alias() -> None:
    wf = WorkflowJson.model_validate(
        {**_BASE, "scheduler": {"cron_expression": "0 9 * * 1", "timezone": "Asia/Kolkata"}}
    )
    assert isinstance(wf.scheduler, WorkflowScheduler)
    assert wf.scheduler.cron_expression == "0 9 * * 1"
    assert wf.scheduler.timezone == "Asia/Kolkata"

    dumped = wf.model_dump(mode="json", by_alias=True)
    assert dumped["scheduler"]["cron_expression"] == "0 9 * * 1"
    # survives a full re-validate (the assembler/refiner round-trip relies on this)
    assert WorkflowJson.model_validate(dumped).scheduler == wf.scheduler


def test_scheduler_timezone_defaults_to_utc() -> None:
    wf = WorkflowJson.model_validate({**_BASE, "scheduler": {"cron_expression": "* * * * *"}})
    assert wf.scheduler is not None
    assert wf.scheduler.timezone == "UTC"


def test_unknown_key_still_rejected() -> None:
    # extra="forbid" stays intact after adding the optional scheduler field.
    with pytest.raises(ValidationError):
        WorkflowJson.model_validate({**_BASE, "bogus_key": 1})
