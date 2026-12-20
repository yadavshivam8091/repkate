"""Runtime credential authorization follows the pinned workflow definition."""

from repkate_backend.modules.workflow_service.runs.runtime_router import (
    _workflow_declares_connector,
)


def test_workflow_declares_only_explicit_flat_connector_steps() -> None:
    workflow = {
        "steps": [
            {
                "id": "send",
                "category": "connector",
                "provider": "slack",
                "action": "send_message",
            },
            {
                "id": "transform",
                "category": "transform",
                "provider": "jsonata",
                "action": "apply",
            },
        ]
    }

    assert _workflow_declares_connector(workflow, "slack")
    assert not _workflow_declares_connector(workflow, "razorpay")
    assert not _workflow_declares_connector(workflow, "jsonata")


def test_requirement_without_connector_step_does_not_authorize_secret() -> None:
    workflow = {
        "requirements": [{"ref": "credential_ref:slack", "kind": "credential"}],
        "steps": [],
    }

    assert not _workflow_declares_connector(workflow, "slack")
