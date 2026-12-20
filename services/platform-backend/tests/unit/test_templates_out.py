"""Template list-card mapping — backend WorkflowTemplate → flat FE catalog shape."""

from __future__ import annotations

from datetime import UTC, datetime

from repkate_backend.modules.workflow_service.definition.models import WorkflowTemplate
from repkate_backend.modules.workflow_service.definition.schemas import TemplateListItemOut


def _template(**over: object) -> WorkflowTemplate:
    base: dict[str, object] = {
        "id": "wftpl_1",
        "slug": "gst-filing",
        "name": "GST Filing",
        "description": "Monthly GST return",
        "status": "active",
        "source": "curated",
        "version": "1.0.0",
        "workflow_json": {"steps": [{"id": "login", "name": "Login"}, {"id": "file"}]},
        "metadata_json": {
            "category": "gst",
            "is_featured": True,
            "tags": ["tax", "monthly"],
            "estimated_time": "10 min",
        },
        "portals_json": {},
        "account_id": None,
    }
    base.update(over)
    t = WorkflowTemplate(**base)
    t.created_at = datetime(2026, 6, 27, tzinfo=UTC)
    return t


def test_from_model_flattens_metadata_for_list_card() -> None:
    out = TemplateListItemOut.from_model(_template())
    assert out.category == "gst"  # from metadata_json
    assert out.is_featured is True
    assert out.tags == ["tax", "monthly"]
    assert out.estimated_time == "10 min"


def test_from_model_defaults_when_metadata_missing() -> None:
    out = TemplateListItemOut.from_model(
        _template(metadata_json={}, workflow_json={})
    )
    assert out.category == "utility"  # default when no category
    assert out.is_featured is False
    assert out.tags == []
    assert out.estimated_time is None
