"""The plan card is the contract: a section is designed against what the person
agreed to, and designed at attach against the draft — not re-invented at publish.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.workflow_app_service.constants import DESIGN_STREAM
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService
from repkate_backend.modules.workflow_app_service.spec.contracts import (
    ActionSpec,
    FieldSpec,
    StageRule,
    TableView,
    TrackerSection,
    Transformer,
    TransformOut,
)
from repkate_backend.modules.workflow_app_service.spec.planned import (
    deviates_from_plan,
    planned_tracker_spec,
)
from repkate_backend.modules.workflow_app_service.spec.worker import SectionDesignWorker

MESSAGE = {
    "section_id": "pasec_1",
    "section_name": "Complaints",
    "account_id": "acc_1",
    "workflow_id": "wf_1",
}
PLANNED = planned_tracker_spec(
    entity="Complaint",
    columns=["Customer", "Issue", "Complaint"],
    stages=["Logged", "Resolved"],
    intake_label="WhatsApp",
)
FACTS = {"archetype": "tracker"}


def _section(names: list[str]) -> TrackerSection:
    columns = [FieldSpec(name="subject", label="Complaint", kind="subject")]
    columns += [FieldSpec(name=n, label=n.title()) for n in names]
    columns.append(FieldSpec(name="state", label="Status", kind="state"))
    return TrackerSection(
        entity_label="Complaint",
        collection=TableView(columns=columns),
        action=ActionSpec(label="Add complaint"),
    )


def _transformer(stages: list[str]) -> Transformer:
    return Transformer(
        out=TransformOut(
            subject="{{$.trigger.phone}}",
            stages=[StageRule(step=f"s_{i}", stage=s.lower(), label=s) for i, s in enumerate(stages)],
        )
    )


class FakeRepo:
    def __init__(self, spec: dict[str, Any] | None) -> None:
        self._spec = spec
        self.stored: dict[str, Any] = {}
        self.unpublished: list[str] = []
        self.failed: list[str] = []

    async def latest_transformer(self, section_id: str) -> None:
        return None

    async def section_spec(self, section_id: str) -> dict[str, Any] | None:
        return self._spec

    async def source_fingerprint(self, section_id: str, workflow_id: str) -> None:
        return None

    async def store_section_design(self, **kwargs: Any) -> None:
        self.stored = kwargs

    async def mark_section_unpublished(self, section_id: str) -> None:
        self.unpublished.append(section_id)

    async def mark_section_failed(self, section_id: str, reason: str) -> None:
        self.failed.append(reason)


class FakeWorkflows:
    """A draft only — nothing has been published."""

    def __init__(self) -> None:
        self.asked_versions: list[str] = []

    async def get_live(self, workflow_id: str, account_id: str) -> None:
        return None

    async def get_version(self, workflow_id: str, version_id: str, account_id: str) -> Any:
        self.asked_versions.append(version_id)
        return SimpleNamespace(
            workflow_json={"steps": []}, workflow_version_id=version_id, content_sha256="draft-sha"
        )

    async def template_app_spec(self, workflow_id: str, account_id: str) -> None:
        return None


class FakeFacts:
    async def facts_for(self, workflow_json: dict[str, Any]) -> dict[str, Any]:
        return FACTS


class FakeDesign:
    def __init__(self, section: TrackerSection, transformer: Transformer) -> None:
        self.calls: list[dict[str, Any]] = []
        self._result = SimpleNamespace(section=section, transformer=transformer, source="authored")

    async def design(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self._result


def _worker(repo: FakeRepo, design: FakeDesign, workflows: FakeWorkflows) -> SectionDesignWorker:
    return SectionDesignWorker(
        queue=None,  # type: ignore[arg-type]
        repository=repo,  # type: ignore[arg-type]
        design=design,  # type: ignore[arg-type]
        facts=FakeFacts(),  # type: ignore[arg-type]
        workflows=workflows,  # type: ignore[arg-type]
    )


DRAFT_MESSAGE = {**MESSAGE, "workflow_version_id": "wfv_draft"}


async def test_the_planned_spec_is_handed_to_the_designer_as_the_contract() -> None:
    repo = FakeRepo(PLANNED)
    design = FakeDesign(_section(["customer", "issue"]), _transformer(["Logged", "Resolved"]))

    await _worker(repo, design, FakeWorkflows()).handle(DRAFT_MESSAGE)

    assert design.calls[0]["planned_spec"] == PLANNED
    assert design.calls[0]["prior_spec"] is None
    assert repo.stored["needs_review"] is False


async def test_a_design_that_drops_an_agreed_column_is_flagged_for_review() -> None:
    repo = FakeRepo(PLANNED)
    design = FakeDesign(_section(["customer"]), _transformer(["Logged", "Resolved"]))

    await _worker(repo, design, FakeWorkflows()).handle(DRAFT_MESSAGE)

    assert repo.stored["needs_review"] is True


async def test_a_message_naming_a_version_designs_against_it_with_nothing_live() -> None:
    repo = FakeRepo(PLANNED)
    workflows = FakeWorkflows()
    design = FakeDesign(_section(["customer", "issue"]), _transformer(["Logged", "Resolved"]))

    await _worker(repo, design, workflows).handle(DRAFT_MESSAGE)

    assert workflows.asked_versions == ["wfv_draft"]
    assert repo.stored["workflow_version_id"] == "wfv_draft"
    assert repo.stored["content_sha256"] == "draft-sha"
    assert repo.unpublished == []


async def test_a_message_without_a_version_still_needs_something_live() -> None:
    repo = FakeRepo(PLANNED)
    design = FakeDesign(_section(["customer", "issue"]), _transformer([]))

    await _worker(repo, design, FakeWorkflows()).handle(MESSAGE)

    assert repo.unpublished == ["pasec_1"]
    assert design.calls == []


def test_deviation_compares_columns_by_name_and_stages_by_label() -> None:
    kept = _section(["customer", "issue"])
    assert not deviates_from_plan(PLANNED, kept, _transformer(["logged", "RESOLVED"]))
    assert deviates_from_plan(PLANNED, kept, _transformer(["Logged"]))
    assert deviates_from_plan(PLANNED, _section(["customer", "issue", "amount"]), _transformer(["Logged", "Resolved"]))
    # A plan that named no stages has no opinion on them; extra keys are ignored.
    loose = {**PLANNED, "view": "board", "planned": {"intake": None}}
    assert not deviates_from_plan(loose, kept, _transformer(["Anything"]))
    assert deviates_from_plan({}, kept, _transformer([]))


# ── Attach enqueues a design pinned to the draft ────────────────────────────


class FakeQueue:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any], str]] = []

    async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
        self.published.append((stream, message, idempotency_key))
        return "msg_1"


class FakeServiceRepo:
    async def get_app(self, app_id: str, account_id: str) -> Any:
        return SimpleNamespace(id=app_id, name="Complaints")

    async def list_sections(self, app_id: str) -> list[tuple[Any, str | None]]:
        return [(SimpleNamespace(id="pasec_1", name="Complaint list", design_status="planned"), None)]

    async def bind_section_source(self, *, section_id: str, workflow_id: str) -> Any:
        return SimpleNamespace(id=section_id, name="Complaint list")

    async def bump_version(self, app_id: str, reason: str) -> None:
        return None


class FakeWorkflowRead:
    def __init__(self, draft: str | None) -> None:
        self._draft = draft

    async def get_draft(self, workflow_id: str, account_id: str) -> Any | None:
        return SimpleNamespace(workflow_version_id=self._draft) if self._draft else None


async def test_binding_a_planned_section_queues_a_design_against_the_draft() -> None:
    queue = FakeQueue()
    service = WorkflowAppService(
        FakeServiceRepo(),  # type: ignore[arg-type]
        workflow_read=FakeWorkflowRead("wfv_draft"),  # type: ignore[arg-type]
        queue=queue,
    )

    bound = await service.bind_planned_section(
        "app_1", section_name="complaint LIST", workflow_id="wf_1", account_id="acc_1"
    )

    assert bound == "pasec_1"
    stream, message, key = queue.published[0]
    assert stream == DESIGN_STREAM
    assert message["workflow_version_id"] == "wfv_draft"
    assert key == "design:pasec_1:wfv_draft"


async def test_no_draft_means_an_unversioned_message_as_before() -> None:
    queue = FakeQueue()
    service = WorkflowAppService(
        FakeServiceRepo(),  # type: ignore[arg-type]
        workflow_read=FakeWorkflowRead(None),  # type: ignore[arg-type]
        queue=queue,
    )

    await service.bind_planned_section(
        "app_1", section_name="Complaint list", workflow_id="wf_1", account_id="acc_1"
    )

    _, message, key = queue.published[0]
    assert "workflow_version_id" not in message
    assert key == "design:pasec_1"


async def test_the_authors_view_and_stages_outlive_the_design() -> None:
    repo = FakeRepo({**PLANNED, "view": "board"})
    design = FakeDesign(_section(["customer", "issue"]), _transformer(["Logged", "Resolved"]))

    await _worker(repo, design, FakeWorkflows()).handle(DRAFT_MESSAGE)

    assert repo.stored["spec"]["view"] == "board"
    assert repo.stored["spec"].get("planned") == PLANNED.get("planned")


# ── The planned screen rides onto the design, minus what the store cannot feed ──


def _planned_with_screen(with_trend: bool) -> dict[str, Any]:
    sources: dict[str, Any] = {"rows": {"kind": "records"}}
    flow = ["table"]
    elements: dict[str, Any] = {
        "table": {"type": "Table", "props": {"source": "rows", "columns": ["subject", "customer", "issue"]},
                  "on": {"open": {"action": "open", "params": {"record": {"$item": "key"}}}}},
    }
    if with_trend:
        # `customer` is a plain field, never a timestamp — a series cannot run along it.
        sources["per_week"] = {"kind": "series", "by": "customer", "period": "week"}
        elements["trend"] = {"type": "Trend", "props": {"label": "New per week", "source": "per_week"}}
        flow.insert(0, "trend")
    elements["page"] = {"type": "Page", "children": flow}
    return {**PLANNED, "sources": sources, "detail": {"fields": ["customer"], "history": True},
            "layout": {"root": "page", "elements": elements}}


async def test_a_planned_block_the_store_cannot_feed_is_dropped_with_a_note() -> None:
    repo = FakeRepo(_planned_with_screen(with_trend=True))
    design = FakeDesign(_section(["customer", "issue"]), _transformer(["Logged", "Resolved"]))

    await _worker(repo, design, FakeWorkflows()).handle(DRAFT_MESSAGE)

    # The designer never sees the screen — only the columns and stages it binds.
    assert "layout" not in design.calls[0]["planned_spec"]
    spec = repo.stored["spec"]
    assert spec["layout"]["elements"]["page"]["children"] == ["table"]
    assert "per_week" not in spec["sources"] and "trend" not in spec["layout"]["elements"]
    assert any("per_week" in note for note in spec["review_notes"])
    assert repo.stored["needs_review"] is True


async def test_a_planned_screen_the_design_can_feed_passes_untouched() -> None:
    planned = _planned_with_screen(with_trend=False)
    repo = FakeRepo(planned)
    design = FakeDesign(_section(["customer", "issue"]), _transformer(["Logged", "Resolved"]))

    await _worker(repo, design, FakeWorkflows()).handle(DRAFT_MESSAGE)

    spec = repo.stored["spec"]
    assert spec["layout"]["elements"]["page"]["children"] == ["table"]
    assert spec["sources"] == {"rows": {"kind": "records", "where": [], "page": 50}}
    assert spec["detail"]["fields"] == ["customer"]
    assert "review_notes" not in spec
    assert repo.stored["needs_review"] is False
