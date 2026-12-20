"""Save-time stamping of each step's `output` from the catalog.

The failure this prevents was observed live: a model authored a Slack step whose
output it called `text`, when the connector returns `message`. Every downstream
`{{$.steps.notify.output.text}}` then validated against the document and resolved
to nothing at runtime. Catalog fact belongs to the catalog.
"""

from __future__ import annotations

import pytest

from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
    WorkflowAdapter,
)

_SLACK = "connector.slack.send_message"
_SLACK_OUTPUT = {"ts": "string", "channel": "string", "message": "string"}


class FakeCatalog:
    def __init__(self, fields: dict[str, dict[str, str]] | None = None) -> None:
        self.fields = {_SLACK: _SLACK_OUTPUT} if fields is None else fields
        self.asked: set[str] | None = None

    async def output_fields_for(self, refs: set[str]) -> dict[str, dict[str, str]]:
        self.asked = refs
        return {ref: shape for ref, shape in self.fields.items() if ref in refs}

    async def capability_versions_for(self, refs: set[str]) -> dict[str, str]:
        return {_SLACK: "1"} if _SLACK in refs else {}


def _adapter(catalog: object | None) -> WorkflowAdapter:
    return WorkflowAdapter(workflows=None, versions=None, catalog=catalog)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_authored_output_is_replaced_by_the_catalog_shape() -> None:
    """Overwrite, not merge: a stale field is worse than none because downstream
    steps reference it and it validates."""
    catalog = FakeCatalog()
    doc = {"steps": [{"id": "notify", "capabilityRef": _SLACK, "output": {"text": "string"}}]}

    stamped = await _adapter(catalog)._stamp_step_outputs(doc)

    assert stamped["steps"][0]["output"] == _SLACK_OUTPUT
    assert stamped["steps"][0]["capabilityVersion"] == "1"
    assert catalog.asked == {_SLACK}


@pytest.mark.asyncio
async def test_a_step_the_catalog_does_not_know_is_left_untouched() -> None:
    ghost = {"id": "x", "capabilityRef": "connector.ghost.act", "output": {"a": "string"}}
    doc = {"steps": [ghost]}

    stamped = await _adapter(FakeCatalog())._stamp_step_outputs(doc)

    assert stamped["steps"][0]["output"] == {"a": "string"}


@pytest.mark.asyncio
async def test_snake_case_capability_ref_is_also_stamped() -> None:
    doc = {"steps": [{"id": "notify", "capability_ref": _SLACK}]}

    stamped = await _adapter(FakeCatalog())._stamp_step_outputs(doc)

    assert stamped["steps"][0]["output"] == _SLACK_OUTPUT
    assert stamped["steps"][0]["capabilityVersion"] == "1"


@pytest.mark.asyncio
async def test_a_failing_catalog_does_not_fail_the_save() -> None:
    """Metadata is a convenience; losing it must not cost the user their work."""

    class Broken:
        async def output_fields_for(self, refs: set[str]) -> dict[str, dict[str, str]]:
            raise RuntimeError("catalog down")

    doc = {"steps": [{"id": "notify", "capabilityRef": _SLACK}]}

    assert await _adapter(Broken())._stamp_step_outputs(doc) == doc


@pytest.mark.asyncio
async def test_no_catalog_is_a_no_op() -> None:
    doc = {"steps": [{"id": "notify", "capabilityRef": _SLACK}]}
    assert await _adapter(None)._stamp_step_outputs(doc) == doc
