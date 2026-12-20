"""Template API projections stay derived from the workflow definition."""

from types import SimpleNamespace

from repkate_backend.modules.workflow_service.definition.schemas.responses import (
    TemplateDetailOut,
    TemplatePreviewOut,
)


def _template() -> SimpleNamespace:
    return SimpleNamespace(
        id="tpl_1",
        name="GST review",
        slug="gst-review",
        description="Prepare and review GST",
        status="active",
        kind="workflow",
        metadata_json={
            "category": "gst",
            "required_connectors": ["stale_connector"],
        },
        workflow_json={
            "steps": [{"id": "login", "name": "GST login"}],
            "requirements": [
                {
                    "ref": "profile_ref:gst",
                    "kind": "profile",
                    "provider_ref": "portal_ref:gst",
                    "required": True,
                },
                {
                    "ref": "credential_ref:gst",
                    "kind": "credential",
                    "provider_ref": "portal_ref:gst",
                    "required": True,
                },
                {
                    "ref": "credential_ref:whatsapp",
                    "kind": "credential",
                    "provider_ref": "connector_ref:whatsapp",
                    "required": True,
                },
                {
                    "ref": "otp_ref:gst",
                    "kind": "otp",
                    "required": False,
                },
            ],
        },
    )


def test_template_preview_derives_required_connectors_from_workflow() -> None:
    response = TemplatePreviewOut.from_model(_template())  # type: ignore[arg-type]

    assert response.required_connectors == ["gst", "whatsapp"]


def test_template_detail_uses_same_required_connector_projection() -> None:
    response = TemplateDetailOut.from_model(_template())  # type: ignore[arg-type]

    assert response.required_connectors == ["gst", "whatsapp"]
