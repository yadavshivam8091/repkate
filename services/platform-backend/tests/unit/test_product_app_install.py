"""Installing a public app: what gets copied, and what is honestly skipped."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_app_service.constants import AppStatus
from repkate_backend.modules.workflow_app_service.exceptions import (
    NothingToInstallError,
    SectionCopyFailedError,
)
from repkate_backend.modules.workflow_app_service.schemas import (
    AppCreate,
    InstallRequest,
    SectionCreate,
)
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService


def _app(**values: Any) -> SimpleNamespace:
    return SimpleNamespace(
        **{
            "id": "papp_src",
            "slug": "gst-desk",
            "name": "GST Desk",
            "description": "Filing and matching.",
            "icon": None,
            "accent": None,
            "status": AppStatus.active,
            "account_id": "acc_platform",
            "category": "tax",
            "featured": False,
            **values,
        }
    )


def _section(section_id: str, name: str, spec: dict[str, Any] | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=section_id, name=name, icon=None, archetype="tracker", spec=spec or {}
    )


class FakeRepo:
    def __init__(self, sections: list[tuple[SimpleNamespace, str | None]]) -> None:
        self._sections = sections
        #: Slugs already used by this account.
        self.taken: set[str] = set()
        self.installed: list[Any] = []
        self.written: dict[str, Any] = {}

    async def get_public_app(self, app_id: str) -> SimpleNamespace | None:
        return _app() if app_id == "papp_src" else None

    async def list_sections(self, app_id: str) -> list[tuple[SimpleNamespace, str | None]]:
        return self._sections

    async def slug_exists(self, slug: str, account_id: str) -> bool:
        return slug in self.taken

    async def install_app(self, **kwargs: Any) -> SimpleNamespace:
        self.installed = kwargs["sections"]
        self.written = kwargs
        return _app(id="papp_mine", account_id="acc_mine", name=kwargs["name"])

    async def installed_source_ids(self, account_id: str) -> set[str]:
        return {"papp_src"} if account_id == "acc_mine" else set()

    async def list_public_apps(self) -> list[SimpleNamespace]:
        return [_app(), _app(id="papp_other", name="Customer Desk")]

    async def install_counts(self) -> dict[str, int]:
        """ "Used by N teams" on a gallery card — one grouped query for the whole
        list, so it is a fake with a dict rather than a call per card."""
        return {"papp_src": 3}


class FakeInstaller:
    """Copies everything except `wf_dead`, which has no live version to read.

    `wf_handbuilt` has no template — the NORMAL case, since publishing an app
    mints no template — so it is copied from its own live version instead.
    """

    def __init__(self) -> None:
        self.created: list[str | None] = []
        self.applied: list[list[dict[str, Any]]] = []
        #: Override which template a workflow resolves to, for the rejected case.
        self.templates: dict[str, str | None] = {}
        #: `(capability_ref, values)` per capability-backed section created.
        self.capabilities: list[tuple[str, dict[str, Any]]] = []

    async def template_of(self, workflow_id: str, account_id: str) -> str | None:
        if workflow_id in self.templates:
            return self.templates[workflow_id]
        if workflow_id in {"wf_handbuilt", "wf_dead"}:
            return None
        return f"wftpl_{workflow_id}"

    async def workflow_card(
        self, workflow_id: str, account_id: str, *, caller: Any
    ) -> dict[str, Any] | None:
        if workflow_id == "wf_dead":
            return None
        return {
            "operations": [
                {"op": "add_step", "step_id": "s1", "capability_ref": "connector.tally.stock"}
            ],
            "changes": [],
            "missing": [],
        }

    async def template_card(self, template_id: str, *, caller: Any) -> dict[str, Any] | None:
        return {"operations": [], "changes": [], "missing": []}

    async def create_from_template(
        self,
        *,
        template_id: str | None,
        name: str,
        caller: Any,
        operations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if template_id == "wftpl_broken":
            return {"workflow_id": None, "problems": ["params.sku: not of type 'array'"]}
        self.created.append(template_id)
        self.applied.append(operations or [])
        return {"workflow_id": f"wf_copy_{len(self.created)}", "problems": []}

    async def create_from_capability(
        self,
        *,
        capability_ref: str,
        name: str,
        caller: Any,
        values: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if capability_ref == "connector.nope.missing":
            return {"workflow_id": None, "problems": ["unknown capability"]}
        self.capabilities.append((capability_ref, values or {}))
        return {"workflow_id": f"wf_cap_{len(self.capabilities)}", "problems": []}


def _service(repo: FakeRepo, installer: FakeInstaller) -> WorkflowAppService:
    return WorkflowAppService(repo, installer=installer)  # type: ignore[arg-type]


async def test_each_section_gets_its_own_copy_with_the_spec_carried_over() -> None:
    spec = {"archetype": "tracker", "entity_label": "Client"}
    repo = FakeRepo([(_section("pasec_1", "Filings", spec), "wf_1")])
    installer = FakeInstaller()

    app = await _service(repo, installer).install(
        "papp_src", InstallRequest(), account_id="acc_mine", caller=object()
    )

    assert app.id == "papp_mine"
    assert installer.created == ["wftpl_wf_1"]
    # A copy, not a reference: its own workflow, and the spec to preview until
    # its own publish designs it.
    assert repo.installed[0].workflow_id == "wf_copy_1"
    assert repo.installed[0].spec == spec
    # Provenance, so the gallery can say "Installed" rather than offering it again.
    assert repo.written["installed_from"] == "papp_src"


async def test_the_gallery_marks_what_this_account_already_installed() -> None:
    repo = FakeRepo([(_section("pasec_1", "Filings"), "wf_1")])

    items = await _service(repo, FakeInstaller()).list_gallery(account_id="acc_mine")

    assert [(item.id, item.installed) for item in items] == [
        ("papp_src", True),
        ("papp_other", False),
    ]
    # "Used by 3 teams" comes from the grouped count, not from a per-card query.
    assert [(item.id, item.install_count) for item in items] == [
        ("papp_src", 3),
        ("papp_other", 0),
    ]
    # Published by another account, so neither card offers unlisting.
    assert not any(item.is_mine for item in items)


async def test_dropped_sections_are_not_installed() -> None:
    repo = FakeRepo(
        [(_section("pasec_1", "Filings"), "wf_1"), (_section("pasec_2", "Invoices"), "wf_2")]
    )
    installer = FakeInstaller()

    await _service(repo, installer).install(
        "papp_src",
        InstallRequest(sections=["pasec_2"]),
        account_id="acc_mine",
        caller=object(),
    )

    assert [item.name for item in repo.installed] == ["Invoices"]


async def test_a_section_with_no_live_version_is_skipped_and_the_rest_still_install() -> None:
    repo = FakeRepo(
        [
            (_section("pasec_1", "Filings"), "wf_dead"),
            (_section("pasec_2", "Invoices"), "wf_2"),
        ]
    )
    installer = FakeInstaller()

    await _service(repo, installer).install(
        "papp_src", InstallRequest(), account_id="acc_mine", caller=object()
    )

    # Nothing to copy from, so it is left out rather than installed empty —
    # a section that could never work is worse than one section fewer.
    assert [item.name for item in repo.installed] == ["Invoices"]


async def test_a_part_the_customer_chose_cannot_be_dropped_silently() -> None:
    """The bug this exists to prevent: a two-part install that returned 201 and
    produced a one-part app, with the reason left in a log line.

    `wftpl_broken` is rejected by the authoring layer. Because the customer
    NAMED both parts, the install must fail and say which part and why — not
    hand over half an app and call it done.
    """
    repo = FakeRepo(
        [
            (_section("pasec_1", "Stock count"), "wf_1"),
            (_section("pasec_2", "Invoices"), "wf_2"),
        ]
    )
    installer = FakeInstaller()
    installer.templates = {"wf_1": "wftpl_broken", "wf_2": "wftpl_2"}

    with pytest.raises(SectionCopyFailedError) as raised:
        await _service(repo, installer).install(
            "papp_src",
            InstallRequest(sections=["pasec_1", "pasec_2"]),
            account_id="acc_mine",
            caller=object(),
        )

    assert "Stock count" in str(raised.value)
    # The validator's own words reach the customer, so "it didn't work" is
    # replaced by which field was wrong.
    assert "not of type 'array'" in str(raised.value)
    assert repo.installed == []


async def test_a_repeat_name_gets_its_own_url_instead_of_being_refused() -> None:
    """Two copies of the same app is a real thing to want — a second warehouse,
    a second GST desk. Only the URL has to be unique."""
    repo = FakeRepo([(_section("pasec_1", "Filings"), "wf_1")])
    repo.taken = {"gst-desk", "gst-desk-2"}

    await _service(repo, FakeInstaller()).install(
        "papp_src", InstallRequest(), account_id="acc_mine", caller=object()
    )

    assert repo.written["slug"] == "gst-desk-3"


async def test_an_app_with_nothing_copyable_fails_instead_of_installing_empty() -> None:
    repo = FakeRepo([(_section("pasec_1", "Filings"), "wf_dead")])

    # Not a 404: the app is right there, it just cannot be copied — the caller
    # has to be able to tell those two apart.
    with pytest.raises(NothingToInstallError):
        await _service(repo, FakeInstaller()).install(
            "papp_src", InstallRequest(), account_id="acc_mine", caller=object()
        )


async def test_a_section_without_a_template_copies_from_its_own_live_version() -> None:
    """The normal case, not the exotic one: listing an app mints no template,
    so a workflow built in the builder arrives with none. It used to be
    reported as un-copyable, which disabled Install on every published app."""
    repo = FakeRepo([(_section("pasec_1", "Filings"), "wf_handbuilt")])
    installer = FakeInstaller()

    await _service(repo, installer).install(
        "papp_src", InstallRequest(), account_id="acc_mine", caller=object()
    )

    assert installer.created == [None]  # created from operations, not a template
    # Unanswered, so the card's own plan is what creates the steps — without
    # this the copy would be an empty workflow.
    assert installer.applied[0][0]["step_id"] == "s1"
    assert repo.installed[0].workflow_id == "wf_copy_1"


async def test_the_setup_card_falls_back_to_the_workflow_when_there_is_no_template() -> None:
    repo = FakeRepo(
        [(_section("pasec_1", "Filings"), "wf_handbuilt"), (_section("pasec_2", "Dead"), "wf_dead")]
    )

    cards = await _service(repo, FakeInstaller()).gallery_setup("papp_src", caller=object())

    # One real plan — which is what the listing reads its steps and connector
    # logos from — and one honest refusal.
    assert [len(card.operations) for card in cards] == [1, 0]
    assert cards[0].error is None
    assert cards[1].error is not None


# ── Building an app from templates directly ─────────────────────────────────


class FakeCreateRepo(FakeRepo):
    """Records what `create_app` was asked to persist."""

    def __init__(self) -> None:
        super().__init__([])
        #: `NewSection` records what backs each section, so a capability-backed
        #: one can be told from a workflow-backed one.
        self.sections: list[Any] = []

    async def create_app(self, **kwargs: Any) -> SimpleNamespace:
        self.sections = kwargs["sections"]
        return _app(id="papp_new", account_id="acc_mine", name=kwargs["name"])


async def test_a_section_can_name_a_template_instead_of_a_workflow() -> None:
    """Three templates, one request. Making the client create three workflows
    first and come back would leave an app half-built if it never did."""
    repo, installer = FakeCreateRepo(), FakeInstaller()

    await _service(repo, installer).create_app(
        AppCreate(
            name="My Ops",
            sections=[
                SectionCreate(
                    name="Filings",
                    template_id="wftpl_gst",
                    operations=[
                        {"op": "set_workflow_input", "name": "gstin", "value": "27AAAAA0000A1Z5"}
                    ],
                ),
                SectionCreate(name="Chasing", workflow_id="wf_existing"),
            ],
        ),
        account_id="acc_mine",
        caller=object(),
    )

    # The template became a real workflow; the existing one was left alone.
    assert [row.workflow_id for row in repo.sections] == ["wf_copy_1", "wf_existing"]
    # Neither came from a capability, so both stay plain workflow sections.
    assert [row.capability_ref for row in repo.sections] == [None, None]
    assert [row.kind for row in repo.sections] == ["workflow", "workflow"]
    # The card's filled-in values travelled with the create — a draft that still
    # asks for the GSTIN would make the card's questions pointless.
    assert installer.applied == [
        [{"op": "set_workflow_input", "name": "gstin", "value": "27AAAAA0000A1Z5"}]
    ]


async def test_a_section_can_be_one_connector_or_agent() -> None:
    """The smallest section there is: one action with its own inputs, no
    workflow authored for it. It still gets a workflow behind it — nothing
    executes a lone capability — so everything downstream is unchanged."""
    repo, installer = FakeCreateRepo(), FakeInstaller()

    await _service(repo, installer).create_app(
        AppCreate(
            name="Stock Desk",
            sections=[
                # Fixed at setup: the company never changes, so the form must not
                # ask for it every single morning.
                SectionCreate(
                    name="Unpaid supplier bills",
                    capability_ref="connector.tally.payables",
                    values={"company": "Acme Pvt Ltd"},
                ),
                # Nothing fixed: a different GSTIN every time, so the form asks.
                SectionCreate(
                    name="Check a GST number", capability_ref="connector.gstn.verify_gstin"
                ),
                # An agent is the same shape — a capability with inputs.
                SectionCreate(name="Draft a reply", capability_ref="agent.support_writer.reply"),
            ],
        ),
        account_id="acc_mine",
        caller=object(),
    )

    assert [row.workflow_id for row in repo.sections] == ["wf_cap_1", "wf_cap_2", "wf_cap_3"]
    # The kind is derived from the ref, so a connector and an agent are told
    # apart without the caller having to say which it is.
    assert [row.kind for row in repo.sections] == ["connector", "connector", "agent"]
    assert [row.capability_ref for row in repo.sections] == [
        "connector.tally.payables",
        "connector.gstn.verify_gstin",
        "agent.support_writer.reply",
    ]
    # What was filled in travelled through; what was not stayed empty, and that
    # emptiness is what makes the form ask on every run.
    assert installer.capabilities == [
        ("connector.tally.payables", {"company": "Acme Pvt Ltd"}),
        ("connector.gstn.verify_gstin", {}),
        ("agent.support_writer.reply", {}),
    ]


async def test_a_capability_that_cannot_be_created_fails_the_whole_app() -> None:
    """Same rule as a template: better no app than one with a section pointing
    at nothing, which reads as broken and hides which half worked."""
    repo, installer = FakeCreateRepo(), FakeInstaller()
    with pytest.raises(NothingToInstallError):
        await _service(repo, installer).create_app(
            AppCreate(
                name="Stock Desk",
                sections=[SectionCreate(name="Nope", capability_ref="connector.nope.missing")],
            ),
            account_id="acc_mine",
            caller=object(),
        )


async def test_a_section_names_exactly_one_source() -> None:
    for kwargs in (
        {},  # none
        {"workflow_id": "wf_1", "template_id": "wftpl_gst"},  # two
        {"workflow_id": "wf_1", "capability_ref": "connector.a.b"},  # two
        {"template_id": "wftpl_gst", "capability_ref": "connector.a.b"},
    ):
        with pytest.raises(ValueError):
            SectionCreate(name="Filings", **kwargs)  # type: ignore[arg-type]

    # Values fill in a CAPABILITY's boxes; against a template or an existing
    # workflow they would be silently ignored, which is worse than refused.
    with pytest.raises(ValueError):
        SectionCreate(name="Filings", template_id="wftpl_gst", values={"gstin": "x"})

    # Operations describe what to fill in on a NEW workflow; against an existing
    # one they would be an unannounced edit.
    with pytest.raises(ValueError):
        SectionCreate(
            name="Filings",
            workflow_id="wf_1",
            operations=[{"op": "rename_workflow", "name": "x"}],
        )


async def test_a_template_that_cannot_be_created_fails_the_whole_app() -> None:
    """Rather than leaving a section pointing at nothing — an app with an empty
    section reads as broken, and the user cannot tell which half worked."""
    repo, installer = FakeCreateRepo(), FakeInstaller()

    with pytest.raises(NothingToInstallError):
        await _service(repo, installer).create_app(
            AppCreate(
                name="My Ops", sections=[SectionCreate(name="Filings", template_id="wftpl_broken")]
            ),
            account_id="acc_mine",
            caller=object(),
        )
    assert repo.sections == []


# ── Setup cards, before anything is copied ──────────────────────────────────


class FakeCardInstaller(FakeInstaller):
    """Serves a template card. `wf_dead` still has neither template nor live
    version, so it is the one section that genuinely cannot be copied."""

    async def template_card(self, template_id: str, *, caller: Any) -> dict[str, Any] | None:
        if template_id == "wftpl_broken":
            return None
        return {
            "operations": [{"op": "set_workflow_input", "name": "gstin", "value": None}],
            "changes": [{"index": 0, "op": "add_step", "label": "add_step: File"}],
            "missing": [{"key": "inputs.gstin", "question": "Which GSTIN is this filing for?"}],
        }


async def test_the_gallery_asks_before_it_copies() -> None:
    """Values are collected FIRST, so the copy lands with them already in it
    rather than as drafts full of blanks the user has just been asked about."""
    repo = FakeRepo([(_section("pasec_1", "Filings"), "wf_1")])

    cards = await _service(repo, FakeCardInstaller()).gallery_setup("papp_src", caller=object())

    assert [card.name for card in cards] == ["Filings"]
    assert [item.key for item in cards[0].missing] == ["inputs.gstin"]
    assert cards[0].error is None


async def test_a_section_that_cannot_be_copied_says_so_without_blocking_the_rest() -> None:
    repo = FakeRepo(
        [
            (_section("pasec_1", "Filings"), "wf_1"),
            (_section("pasec_2", "Nothing live"), "wf_dead"),
        ]
    )

    cards = await _service(repo, FakeCardInstaller()).gallery_setup("papp_src", caller=object())

    assert cards[0].error is None
    assert cards[1].error == "This part can't be copied into your account."


async def test_the_card_s_answers_travel_into_the_copy() -> None:
    repo = FakeRepo([(_section("pasec_1", "Filings"), "wf_1")])
    installer = FakeCardInstaller()

    await _service(repo, installer).install(
        "papp_src",
        InstallRequest(
            operations={
                "pasec_1": [
                    {"op": "set_workflow_input", "name": "gstin", "value": "27AAAAA0000A1Z5"}
                ]
            }
        ),
        account_id="acc_mine",
        caller=object(),
    )

    assert installer.applied == [
        [{"op": "set_workflow_input", "name": "gstin", "value": "27AAAAA0000A1Z5"}]
    ]
