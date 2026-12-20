"""App lifecycle and view assembly.

The view is assembled here, backend-side, and handed to an RSC page whole. The
browser never sees which workflow or step backs a section — only the section's
name and its resolved rows.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import TypeAdapter, ValidationError

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseService
from repkate_backend.core.exceptions import ValidationError as InvalidInput
from repkate_backend.core.logging import get_logger, log_method
from repkate_backend.shared.interactions import ClarificationItem

from .actions import BROWSER_ONLY, SeenKeys, dispatch, dispatch_many, is_bulk, permitted
from .actions.dispatch import Refused
from .constants import (
    DESIGN_STREAM,
    SECTION_ROW_LIMIT,
    SECTION_RUN_LIMIT,
    SOURCE_SCAN_LIMIT,
    TREND_DAYS,
    AppStatus,
)
from .exceptions import (
    AppNotFoundError,
    AppSlugTakenError,
    CommentNotFoundError,
    NothingToInstallError,
    NothingToListError,
    NotYourCommentError,
    SectionBusyError,
    SectionCopyFailedError,
    SectionDormantError,
    SectionNotFoundError,
    UnrecognisedCursorError,
)
from .models import ProductApp
from .ports import (
    InteractionsPort,
    ProfilePort,
    RunReadPort,
    RunTriggerPort,
    SchedulePort,
    WorkflowCopyPort,
    WorkflowPublishPort,
    WorkflowReadPort,
)
from .repository import InstalledSection, NewSection, WorkflowAppRepository
from .schemas import (
    ActionOut,
    ActionRequest,
    ActivityEntryOut,
    AppCreate,
    AppListItemOut,
    AppListSectionOut,
    AppOut,
    AppPublishOut,
    AppRecordOut,
    AppRestoreOut,
    AppTileOut,
    AppUpdate,
    AppVersionOut,
    AppViewOut,
    CommentCreate,
    CommentOut,
    CommentsOut,
    GalleryItemOut,
    GallerySectionOut,
    GallerySectionSetupOut,
    HistoryOut,
    InboxItemOut,
    InstallRequest,
    RelatedGroupOut,
    RelatedOut,
    RowDetailOut,
    RowsPageOut,
    RunAcceptedOut,
    SectionCreate,
    SectionPublishOut,
    SectionUpdate,
    SectionViewOut,
    SetupSectionOut,
    SourceResultOut,
    SourcesOut,
    StageTileOut,
    TimelineEntryOut,
    TrendPointOut,
)
from .sources.history import history
from .sources.predicates import Clock
from .sources.resolve import Page, SectionData, resolve, resolve_one
from .spec.contracts import SectionSpec, Transformer, TransformStore
from .spec.edit import LayoutOpError, apply_ops, refusal
from .spec.grammar.blocks import Interface
from .spec.grammar.facts import SectionFacts
from .spec.grammar.recipes import recipes_for
from .spec.grammar.schema import interface_schema
from .spec.grammar.sources import Records, Related, Sort, Source
from .spec.layout import default_interface
from .spec.project import row_of, run_facts_of, stage_tiles, state_of, timeline_of
from .spec.validate import section_facts, validate_interface
from .store.ports import StorePort, StoreRow, StoreUnavailable

log = get_logger(__name__)

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")
_SECTION_SPEC: TypeAdapter[Any] = TypeAdapter(SectionSpec)
_SOURCE: TypeAdapter[Any] = TypeAdapter(Source)
_IN_FLIGHT = {"queued", "running", "waiting_approval"}


def _slugify(name: str) -> str:
    return _SLUG_STRIP.sub("-", name.lower()).strip("-")[:100] or "app"


class WorkflowAppService(BaseService):
    def __init__(
        self,
        repository: WorkflowAppRepository,
        *,
        workflow_read: WorkflowReadPort | None = None,
        run_read: RunReadPort | None = None,
        run_trigger: RunTriggerPort | None = None,
        schedules: SchedulePort | None = None,
        installer: WorkflowCopyPort | None = None,
        interactions: InteractionsPort | None = None,
        publisher: WorkflowPublishPort | None = None,
        activity: Any = None,
        queue: Any | None = None,
        store: StorePort | None = None,
        profiles: ProfilePort | None = None,
    ) -> None:
        self._repo = repository
        self._queue = queue
        #: Recently answered action keys, so a double press acts once.
        self._seen = SeenKeys()
        self._store = store
        self._profiles = profiles
        self._workflow_read = workflow_read
        self._run_read = run_read
        self._run_trigger = run_trigger
        self._schedules = schedules
        self._installer = installer
        self._interactions = interactions
        self._publisher = publisher
        #: `shared.activity.ActivityService`. Untyped on purpose: this module
        #: takes it as a collaborator, not as a dependency to import.
        self._activity = activity
        #: Absent when no authoring model is configured — the wizard then keeps
        #: the labels it already had, which is exactly today's behaviour.

    # ── Interface grammar (interface.v2) — `InterfaceCatalogPort` ───────────

    def recipes_for(
        self,
        domain_hint: str | None,
        section_facts: dict[str, Any],
        *,
        leads_with: str | None = None,
        buttons: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        facts = SectionFacts.model_validate(section_facts)
        composed = recipes_for(domain_hint, facts, leads_with=leads_with, buttons=buttons)
        review = validate_interface(composed, facts)
        for note in review.notes:
            log.warning("recipe_block_dropped", section=facts.section, note=note.message)
        return review.interface.model_dump(mode="json", by_alias=True, exclude_none=True)

    async def store_key_stable(self, keeps: str) -> bool:
        """Whether the store the plan named gives every row a key that survives
        rows being added or removed. Catalog metadata, never a name in code;
        a store we cannot ask about is treated as not stable."""
        if self._store is None or not (keeps or "").strip():
            return False
        try:
            return await self._store.key_stable(keeps)
        except Exception:  # noqa: BLE001 — an unanswerable catalog is "not stable"
            return False

    def interface_schema(self) -> dict[str, Any]:
        return interface_schema()

    @log_method(level="info")
    async def change_layout(
        self,
        app_id: str,
        section_name: str,
        ops: list[dict[str, Any]],
        *,
        account_id: str,
    ) -> dict[str, Any]:
        """Edit ONE section's screen: the ops are applied to a copy, the whole
        thing goes through the same validator that guards every layout, and it
        is written only if the edit broke nothing. Columns, the transformer and
        the store are never touched — a layout edit is only ever a layout edit.

        `{"ok": True, "layout": [...]}` or `{"ok": False, "reason": <plain words>}`.
        """
        await self._require_app(app_id, account_id)
        sections = await self._repo.list_sections(app_id)
        wanted = (section_name or "").strip().lower()
        section = next((row for row, _ in sections if row.name.strip().lower() == wanted), None)
        # The parts that HAVE a screen: the only ones an edit can name, and the
        # correction when the model named a part that has none.
        with_screen = [row.name for row, _ in sections if (row.spec or {}).get("layout")]
        instead = f" The parts with a screen are: {', '.join(with_screen)}." if with_screen else ""
        if section is None:
            return {"ok": False, "retry": True,
                    "reason": f"This app has no part called {section_name!r}.{instead}"}
        interface, facts, _ = await self._section_interface(section)
        if interface is None or facts is None:
            return {"ok": False, "retry": True,
                    "reason": f"'{section.name}' has no screen of its own.{instead}"}
        # The notes the CURRENT screen already carries; only new ones are the
        # edit's fault, and they are what refuses it.
        before = {note.message for note in validate_interface(interface, facts).notes}
        screen = _screen_inventory(interface)
        try:
            edited = apply_ops(interface, ops)
        except LayoutOpError as exc:
            log.info("layout_change_rejected", section_id=section.id, ops=ops, reason=str(exc))
            return {"ok": False, "reason": str(exc), "screen": screen}
        review = validate_interface(edited, facts)
        if new_notes := [n for n in review.notes if n.message not in before]:
            log.info("layout_change_refused", section_id=section.id,
                     notes=[n.message for n in new_notes])
            return {"ok": False, "reason": refusal(new_notes, facts), "screen": screen}
        # What is stored is the EDIT, not the validator's pruned copy: the
        # review is the gate, and a block the facts here cannot fully see
        # (a button for another part) must not vanish because of a move.
        spec = dict(section.spec or {})
        spec.update(edited.model_dump(mode="json", by_alias=True, exclude_none=True))
        await self._repo.update_section(section.id, app_id, spec=spec)
        root = edited.layout
        order = list(getattr(root.elements[root.root], "children", []))
        log.info("layout_changed", section_id=section.id, ops=[o.get("op") for o in ops], order=order)
        return {"ok": True, "section": section.name, "layout": order}

    # ── Access ──────────────────────────────────────────────────────────────
    #
    # There is no app-scoped role table: an app belongs to an account, and the
    # caller's account membership already decided what they may do. Apps only
    # ever RESTRICT (by account), never widen.

    async def _require_app(self, app_id: str, account_id: str) -> ProductApp:
        app = await self._repo.get_app(app_id, account_id)
        if app is None:
            raise AppNotFoundError("App not found")
        return app

    # ── Lifecycle ───────────────────────────────────────────────────────────

    async def _record(
        self,
        *,
        account_id: str,
        action: str,
        subject_type: str,
        subject_id: str,
        summary: str,
        caller: Any = None,
        actor_user_id: str | None = None,
        **fields: Any,
    ) -> None:
        """One line in the product-wide log, if one is wired.

        Never raises: an app that was created and then failed to be logged is
        still created, and a 500 on the way out would be the worse outcome.
        """
        if self._activity is None:
            return
        actor = actor_user_id or getattr(caller, "user_id", None)
        await self._activity.record(
            account_id=account_id,
            action=action,
            subject_type=subject_type,
            subject_id=subject_id,
            summary=summary,
            actor_user_id=actor,
            # "system" is for work nobody asked for — a design worker, a
            # scheduler. An action with no actor id that a person DID ask for
            # would be a lie about who did it.
            actor_kind="user" if actor else "system",
            **fields,
        )

    async def _free_slug(self, name: str, account_id: str) -> str:
        """A URL for this app that no other app in the account is using.

        The NAME may repeat — two copies of the same marketplace app is a real
        thing to want, and refusing the second was the whole of the "already
        exists" wall. Only the slug has to be unique, because it is the address
        (`/workflowapp/{slug}`), so a repeat gets `-2`, `-3` and so on.

        Bounded: after 50 tries something is wrong with the account rather than
        with this name, and looping forever would be worse than saying so.
        """
        base = _slugify(name)
        if not await self._repo.slug_exists(base, account_id):
            return base
        for suffix in range(2, 51):
            candidate = f"{base}-{suffix}"[:100]
            if not await self._repo.slug_exists(candidate, account_id):
                return candidate
        raise AppSlugTakenError(f"Too many apps named {name!r} already")

    async def sections_using_workflow(
        self, workflow_id: str, account_id: str
    ) -> list[tuple[str, str, str]]:
        """Read-through for `workflow_service`, which asks before archiving a
        workflow. Kept thin on purpose — the rule lives with the archive, the
        fact lives here."""
        return await self._repo.sections_using_workflow(workflow_id, account_id)

    @log_method(level="info")
    async def create_app(
        self, body: AppCreate, *, account_id: str, caller: Any = None
    ) -> AppOut:
        slug = await self._free_slug(body.name, account_id)
        sections = [await self._new_section(section, caller) for section in body.sections]
        app = await self._repo.create_app(
            account_id=account_id,
            slug=slug,
            status=AppStatus.draft if body.draft else AppStatus.active,
            name=body.name,
            description=body.description,
            icon=body.icon,
            accent=body.accent,
            sections=sections,
            spec=body.spec,
        )
        await self._queue_section_design(app.id, account_id)
        await self._record(
            account_id=account_id,
            action="created",
            subject_type="app",
            subject_id=app.id,
            subject_label=app.name,
            summary=f"{app.name} was created",
            app_id=app.id,
            caller=caller,
            details={"draft": bool(body.draft), "sections": len(body.sections)},
        )
        return AppOut.model_validate(app)

    async def _new_section(self, section: SectionCreate, caller: Any) -> NewSection:
        """The row to write for one requested section. A PLANNED one carries
        its spec and no workflow — the part that feeds it is bound later."""
        if section.planned_spec is not None:
            return NewSection(
                name=section.name, workflow_id=None, icon=section.icon,
                planned_spec=section.planned_spec,
            )
        return NewSection(
            name=section.name,
            workflow_id=await self._workflow_for(section, caller),
            icon=section.icon,
            capability_ref=section.capability_ref,
        )

    async def _workflow_for(self, section: SectionCreate, caller: Any) -> str:
        """The workflow this section points at — created from its template, or
        from a single capability, when that is what the caller gave.

        Creating here rather than making the client do it first keeps "build an
        app from three templates" one request, and keeps the app and its
        workflows from ever half-existing: a template that cannot instantiate
        fails the create instead of leaving an empty section behind.

        A capability section gets a ONE-STEP workflow. Nothing executes a lone
        capability — the engine runs a plan compiled from a document and an
        app's rows are projected from runs — so the one-step encoding is what
        lets every path after this point stay unchanged.
        """
        if section.workflow_id:
            return section.workflow_id
        if self._installer is None:  # pragma: no cover — wiring guard
            raise NothingToInstallError("Creating this section is unavailable")

        if section.capability_ref:
            made = await self._installer.create_from_capability(
                capability_ref=section.capability_ref,
                name=section.name,
                caller=caller,
                values=section.values,
            )
            source = "capability"
        else:
            made = await self._installer.create_from_template(
                template_id=str(section.template_id),
                name=section.name,
                caller=caller,
                operations=section.operations,
            )
            source = "template"

        if not made.get("workflow_id"):
            raise NothingToInstallError(
                f"{section.name!r} could not be created from its {source}"
                + (f": {'; '.join(made['problems'])}" if made.get("problems") else "")
            )
        return str(made["workflow_id"])

    async def _queue_section_design(self, app_id: str, account_id: str) -> None:
        """One message per section. Designing inline would make the user wait on
        a model call per section, and one failure would sink the whole create."""
        if self._queue is None:
            return
        for section, workflow_id in await self._repo.list_sections(app_id):
            if workflow_id:
                await self._enqueue_design(
                    section.id, section.name, account_id=account_id, workflow_id=workflow_id
                )

    async def _enqueue_design(
        self, section_id: str, section_name: str, *, account_id: str, workflow_id: str
    ) -> None:
        """Queue one section design, pinned to the pending DRAFT when there is
        one so the app shows real columns before publish. The version keys the
        message: a re-saved part designs again, a retry does not."""
        if self._queue is None:
            return
        draft = (
            await self._workflow_read.get_draft(workflow_id, account_id)
            if self._workflow_read is not None
            else None
        )
        version_id = str(getattr(draft, "workflow_version_id", "") or "")
        message = {
            "section_id": section_id,
            "section_name": section_name,
            "account_id": account_id,
            "workflow_id": workflow_id,
        }
        if version_id:
            message["workflow_version_id"] = version_id
        await self._queue.publish(
            DESIGN_STREAM,
            message,
            f"design:{section_id}:{version_id}" if version_id else f"design:{section_id}",
        )

    # ── The "Needs you" inbox ───────────────────────────────────────────────

    #: Machine interaction type → the four things a user recognises. Anything
    #: unlisted is deliberately dropped: an app never shows a row it cannot
    #: phrase, and `compose_workflow` is not this user's problem.
    _INBOX_KINDS = {
        "approval": ("approval", "Needs your approval"),
        "otp": ("code", "A code was texted to you"),
        "guided_login": ("sign_in", "Sign in to continue"),
        "browser_takeover": ("sign_in", "Sign in to continue"),
        "credential_request": ("connect", "An account needs reconnecting"),
        "missing_requirements": ("connect", "Something needs setting up"),
        "runtime_user_input": ("input", "A detail is needed"),
    }

    async def list_inbox(self, app_id: str, *, account_id: str) -> list[InboxItemOut]:
        """Everything in THIS app waiting on a human, soonest deadline first.

        Scoped by the app's own workflows: an app never shows work belonging to
        another app, which is what makes it safe to open one on a phone.
        """
        await self._require_app(app_id, account_id)
        if self._interactions is None:  # pragma: no cover — wiring guard
            return []
        sections = {
            workflow_id: section
            for section, workflow_id in await self._repo.list_sections(app_id)
            if workflow_id
        }
        items: list[InboxItemOut] = []
        for row in await self._interactions.list_pending(account_id):
            section = sections.get(str(row.get("workflow_id") or ""))
            if section is None:
                continue
            mapped = self._INBOX_KINDS.get(str(row.get("kind") or ""))
            if mapped is None:
                continue
            kind, title = mapped
            items.append(
                InboxItemOut(
                    id=str(row["id"]),
                    kind=kind,
                    title=title,
                    detail=row.get("prompt"),
                    section_id=section.id,
                    section_name=section.name,
                    expires_at=row.get("expires_at"),
                )
            )
        # Soonest deadline first; undated items sort last rather than blocking
        # a countdown that actually matters.
        items.sort(key=lambda item: (item.expires_at is None, item.expires_at))
        return items

    @log_method(level="info")
    async def respond(
        self, app_id: str, interaction_id: str, response: dict[str, Any], *, account_id: str
    ) -> None:
        """Answer one inbox item. The interaction service resumes the run — this
        module deliberately owns no resume path of its own."""
        await self._require_app(app_id, account_id)
        if self._interactions is None:  # pragma: no cover — wiring guard
            raise SectionDormantError("Responding is unavailable")
        await self._interactions.complete(interaction_id, account_id, response)

    # ── Gallery ─────────────────────────────────────────────────────────────

    async def list_gallery(self, *, account_id: str) -> list[GalleryItemOut]:
        """Public apps, from every account. Sections are named, never their
        workflows — the gallery speaks the same language the app does.

        `installed` and `is_mine` are computed here so the card can say
        "Installed" or "Yours" without the browser cross-referencing two lists.
        """
        installed = await self._repo.installed_source_ids(account_id)
        counts = await self._repo.install_counts()
        items: list[GalleryItemOut] = []
        for app in await self._repo.list_public_apps():
            sections = await self._repo.list_sections(app.id)
            providers, steps = await self._gallery_shape(app, sections)
            items.append(
                GalleryItemOut(
                    id=app.id,
                    name=app.name,
                    description=app.description,
                    icon=app.icon,
                    accent=app.accent,
                    category=app.category,
                    installed=app.id in installed,
                    is_mine=app.account_id == account_id,
                    featured=bool(app.featured),
                    sections=[
                        GallerySectionOut(id=section.id, name=section.name, icon=section.icon)
                        for section, _ in sections
                    ],
                    providers=providers,
                    step_count=steps,
                    install_count=counts.get(app.id, 0),
                )
            )
        return items

    async def _gallery_shape(
        self, app: Any, sections: list[tuple[Any, str | None]]
    ) -> tuple[list[str], int]:
        """What a public app touches, and roughly how big it is.

        Read from each part's LIVE workflow — the published app is what is
        running, so the draft would describe something nobody can install. Reads
        under the PUBLISHER's account, not the caller's: a stranger browsing the
        marketplace has no access to those workflows, which is exactly why the
        gallery payload never carries their ids.

        One read per part. Public apps are few, and the alternative — a
        `providers` column to keep in step with every republish — is a cache
        with no invalidation story.
        """
        if self._workflow_read is None:
            return [], 0
        providers: list[str] = []
        steps = 0
        for _section, workflow_id in sections:
            if not workflow_id:
                continue
            live = await self._workflow_read.get_live(workflow_id, app.account_id)
            document = getattr(live, "workflow_json", None) or (
                live.get("workflowJson") if isinstance(live, dict) else None
            )
            for step in (document or {}).get("steps") or []:
                if not isinstance(step, dict):
                    continue
                steps += 1
                ref = str(step.get("capabilityRef") or step.get("capability_ref") or "")
                parts = ref.split(".")
                # Only a three-part `connector.*` ref names a brand; `logic.*`
                # and `agent.*` steps have no logo to show.
                if len(parts) >= 3 and parts[0] == "connector" and parts[1] not in providers:
                    providers.append(parts[1])
        return providers, steps

    async def gallery_preview(self, app_id: str) -> AppViewOut:
        """A public app rendered as it WOULD look, with no rows.

        Safe to serve to anyone: specs never contain a workflow id (see the
        note on ProductAppSection.spec), so this exposes layout and nothing
        about how the app is built.

        Rows are deliberately EMPTY rather than sampled. Invented rows in a
        gallery read as someone else's real records the moment one looks
        plausible, and that is not a trust cost worth a nicer screenshot. The
        stage tiles keep their labels at zero, so the shape is honest and the
        content is absent.

        Costs two selects — no run projection, no run tables — because there
        are no rows to project.
        """
        app = await self._repo.get_public_app(app_id)
        if app is None:
            raise AppNotFoundError("App not found")

        sections: list[SectionViewOut] = []
        for section, _workflow_id in await self._repo.list_sections(app_id):
            spec = dict(section.spec or {})
            # Stage LABELS live on the transformer (`transform.out.stages`), not
            # on the section spec — the spec holds layout, the transformer holds
            # the lens that names a step "Interview". Reading the spec for them
            # (the first attempt) silently produced zero tiles.
            transformer = await self._repo.latest_transformer(section.id)
            transform: dict[str, Any] = dict(transformer.transform or {}) if transformer else {}
            out = transform.get("out")
            raw_stages = out.get("stages") if isinstance(out, dict) else None
            stages: list[Any] = raw_stages if isinstance(raw_stages, list) else []
            sections.append(
                SectionViewOut(
                    id=section.id,
                    name=section.name,
                    icon=section.icon,
                    position=section.position,
                    design_status=section.design_status,
                    spec=spec,
                    rows=[],
                    total_rows=0,
                    attention_rows=0,
                    # Labels only — a preview must not imply volume it cannot have.
                    stage_tiles=[
                        StageTileOut(
                            label=str(stage.get("label") or stage.get("key") or ""),
                            count=0,
                        )
                        for stage in stages
                        if isinstance(stage, dict)
                    ],
                )
            )

        return AppViewOut(
            id=app.id,
            slug=app.slug,
            name=app.name,
            description=app.description,
            icon=app.icon,
            accent=app.accent,
            status=app.status,
            spec=dict(app.spec or {}),
            role="viewer",
            # The viewer does not own this app: every action must render inert.
            can_run=False,
            can_manage=False,
            sections=sections,
        )

    async def gallery_setup(
        self, app_id: str, *, caller: Any
    ) -> list[GallerySectionSetupOut]:
        """Each section's setup card, before anything is copied.

        Values are collected BEFORE the copy exists, so an installed app is not
        a pile of drafts full of blanks the user has already been asked about.
        A section that cannot be copied says so and does not block the others.
        """
        source = await self._repo.get_public_app(app_id)
        if source is None:
            raise AppNotFoundError("App not found")
        if self._installer is None:  # pragma: no cover — wiring guard
            raise NothingToInstallError("Installing is unavailable")

        cards: list[GallerySectionSetupOut] = []
        for section, workflow_id in await self._repo.list_sections(source.id):
            row = GallerySectionSetupOut(section_id=section.id, name=section.name)
            card = await self._section_card(workflow_id, source.account_id, caller=caller)
            if card is None:
                # No live version, or its steps no longer validate. Saying so
                # beats installing a section that could never be switched on.
                row.error = "This part can't be copied into your account."
            else:
                row.operations = card.get("operations") or []
                row.changes = card.get("changes") or []
                row.missing = [
                    ClarificationItem.model_validate(item)
                    for item in card.get("missing") or []
                ]
            cards.append(row)
        return cards

    async def _section_card(
        self, workflow_id: str | None, account_id: str, *, caller: Any
    ) -> dict[str, Any] | None:
        """A section's setup plan, from its template if it has one.

        Most published apps have none: nothing mints a template when an app is
        listed, so a workflow built in the builder — the normal way — arrives
        here with `workflow_template_id` null. Treating that as "can't be
        copied" (what this did) disabled Install on every such app and left the
        listing with no steps and no connectors to show, because the plan those
        are read from was never built.
        """
        if not workflow_id or self._installer is None:
            return None
        template_id = await self._installer.template_of(workflow_id, account_id)
        card = (
            await self._installer.template_card(template_id, caller=caller)
            if template_id
            else None
        )
        # Also the fallback when a template stops validating — the workflow
        # that is actually running is the better source either way.
        if card is None:
            card = await self._installer.workflow_card(workflow_id, account_id, caller=caller)
        return card

    @log_method(level="info")
    async def install(
        self, app_id: str, body: InstallRequest, *, account_id: str, caller: Any
    ) -> AppOut:
        """Copy a public app into this account as drafts.

        Nothing is published here: the copy's workflows need this account's own
        credentials, and the user may edit them first. Publishing each one — the
        normal deploy path — is what designs its section, so an edited workflow
        always ends up with an app that matches it.
        """
        source = await self._repo.get_public_app(app_id)
        if source is None:
            raise AppNotFoundError("App not found")
        if self._installer is None:  # pragma: no cover — wiring guard
            raise NothingToInstallError("Installing is unavailable")

        wanted = set(body.sections or [])
        installed: list[InstalledSection] = []
        for section, workflow_id in await self._repo.list_sections(source.id):
            if wanted and section.id not in wanted:
                continue
            # Whether the CUSTOMER named this part. An unnamed part that cannot
            # be copied is fair to leave out — nobody asked for it, and the
            # listing already crosses it out. A part they explicitly chose is
            # different: silently dropping it is what produced one-part copies
            # of two-part apps.
            requested = section.id in wanted
            if not workflow_id:
                if requested:
                    raise SectionCopyFailedError(
                        f"{section.name!r} has no workflow behind it any more."
                    )
                continue
            template_id = await self._installer.template_of(workflow_id, source.account_id)
            # What this section's setup card collected. Empty when the app was
            # added without customising it.
            operations = body.operations.get(section.id) or []
            if not template_id:
                # No template: the plan is not a set of tweaks on top of a
                # starting document, it IS the document. So an unanswered
                # section falls back to the card's own operations rather than
                # creating an empty workflow.
                card = await self._section_card(workflow_id, source.account_id, caller=caller)
                if card is None:
                    log.warning("install_section_not_copyable", section_id=section.id)
                    if requested:
                        raise SectionCopyFailedError(
                            f"{section.name!r} can no longer be copied — its workflow "
                            "has no published version."
                        )
                    continue
                operations = operations or card["operations"]
            copy = await self._installer.create_from_template(
                template_id=template_id,
                name=section.name,
                caller=caller,
                operations=operations,
            )
            copy_id = copy.get("workflow_id")
            if not copy_id:
                # NEVER a `continue`. This used to skip the part, and the
                # install then returned 201 with a cheerful payload — the
                # customer chose two parts, got one, and was told it worked.
                # Installing is all-or-nothing: an app missing half of itself
                # is worse than an error you can act on.
                log.warning(
                    "install_section_copy_failed",
                    section_id=section.id,
                    problems=copy.get("problems"),
                )
                if requested:
                    raise SectionCopyFailedError(
                        f"{section.name!r} could not be set up"
                        + (f": {'; '.join(copy['problems'])}" if copy.get("problems") else "")
                    )
                continue
            installed.append(
                InstalledSection(
                    name=section.name,
                    icon=section.icon,
                    workflow_id=copy_id,
                    archetype=str(section.archetype),
                    # Shown as the preview until this copy's own publish
                    # designs it against whatever the workflow ends up being.
                    spec=section.spec or {},
                )
            )
        if not installed:
            raise NothingToInstallError(
                "Nothing in this app could be copied into your account"
            )

        name = body.name or source.name
        slug = await self._free_slug(name, account_id)
        app = await self._repo.install_app(
            account_id=account_id,
            status=AppStatus.draft if body.draft else AppStatus.active,
            slug=slug,
            name=name,
            description=source.description,
            icon=source.icon,
            accent=source.accent,
            installed_from=source.id,
            sections=installed,
        )
        await self._record(
            account_id=account_id,
            action="installed",
            subject_type="app",
            subject_id=app.id,
            subject_label=app.name,
            summary=f"{app.name} was installed from the marketplace",
            app_id=app.id,
            caller=caller,
            details={"from": source.id, "sections": len(installed)},
        )
        return AppOut.model_validate(app)

    @log_method(level="info")
    async def mark_reviewed(self, app_id: str, section_id: str, *, account_id: str) -> None:
        """Someone looked at what changed. Clears the banner until the next
        real change — never cleared automatically, since the point is that a
        person saw it."""
        await self._require_app(app_id, account_id)
        if not await self._repo.clear_review(section_id, app_id):
            raise SectionNotFoundError("Section not found")

    async def setup_view(self, app_id: str, *, account_id: str) -> list[SetupSectionOut]:
        """What still stands between an installed app and working.

        Readiness itself is not re-derived here — the platform already has
        `GET /workflows/{id}/readiness`, and duplicating it would let the setup
        page disagree with what publishing then enforces.
        """
        await self._require_app(app_id, account_id)
        sections: list[SetupSectionOut] = []
        for section, workflow_id in await self._repo.list_sections(app_id):
            sections.append(
                SetupSectionOut(
                    section_id=section.id,
                    name=section.name,
                    workflow_id=workflow_id,
                    is_live=await self._is_live(workflow_id, account_id),
                    design_status=str(section.design_status),
                )
            )
        return sections

    @log_method(level="info")
    async def publish_app(
        self, app_id: str, *, account_id: str, caller: Any = None
    ) -> AppPublishOut:
        """Switch the app on: publish every section's workflow that isn't already.

        One button, because "2 of my 3 sections are live" is not a state anyone
        should be in. Connections are gathered across ALL sections first and
        deduped — two sections needing Gmail is one thing to connect, asked once.
        That is the whole reason connections were left out of the setup card.

        Nothing publishes while anything is outstanding. Once past that gate each
        workflow is published on its own: one failing does not un-publish the
        ones that worked, because a workflow that went live may already have
        scheduled itself, and reversing that is worse than saying which section
        still needs attention. A draft app whose every part went live is
        promoted to active here too.
        """
        app = await self._require_app(app_id, account_id)
        if self._publisher is None:  # pragma: no cover — wiring guard
            raise NothingToInstallError("Publishing is unavailable")

        pending: list[tuple[Any, str]] = []
        results: list[SectionPublishOut] = []
        outstanding: dict[str, ClarificationItem] = {}
        for section, workflow_id in await self._repo.list_sections(app_id):
            if not workflow_id:
                results.append(
                    SectionPublishOut(
                        section_id=section.id, name=section.name, live=False,
                        error="This section has no workflow behind it.",
                    )
                )
                continue
            if await self._is_live(workflow_id, account_id) and not await self._has_draft(
                workflow_id, account_id
            ):
                # Already live AND nothing waiting: adding a section later and
                # pressing Publish again must not re-deploy the healthy ones.
                #
                # The second half of that test is what was missing. "Already
                # live" alone also skipped a live section with unpublished edits,
                # so pressing "Publish changes" answered live=True and promoted
                # nothing — the button could never do the one thing it is for.
                results.append(
                    SectionPublishOut(section_id=section.id, name=section.name, live=True)
                )
                continue
            for item in await self._publisher.outstanding(
                workflow_id, account_id=account_id
            ):
                outstanding.setdefault(item.key, item)
            pending.append((section, workflow_id))

        if outstanding:
            return AppPublishOut(
                live=False,
                sections=[
                    *results,
                    *(
                        SectionPublishOut(
                            section_id=section.id, name=section.name, live=False
                        )
                        for section, _ in pending
                    ),
                ],
                outstanding=list(outstanding.values()),
            )

        for section, workflow_id in pending:
            error = await self._publisher.publish(workflow_id, caller=caller)
            results.append(
                SectionPublishOut(
                    section_id=section.id,
                    name=section.name,
                    live=error is None,
                    error=error,
                )
            )
        live = bool(results) and all(row.live for row in results)
        if live and app.status == AppStatus.draft:
            # Every part is on: a draft built in the chat is finished the same
            # way one built in the wizard is — Publish IS switching it on.
            await self._promote_draft(app, account_id=account_id, caller=caller)
        return AppPublishOut(live=live, sections=results)

    @log_method(level="info")
    async def set_public(
        self, app_id: str, *, public: bool, category: str | None, account_id: str
    ) -> AppOut:
        """List your own app in everyone's gallery, or take it back off.

        Listing REQUIRES at least one live part. An install copies a part's live
        version, so an app whose parts are all drafts is a listing nobody can
        install — and the gallery rendered it as an empty shell with a working
        Install button that then failed. Taking an app back off the gallery is
        never blocked; only putting it on.
        """
        await self._require_app(app_id, account_id)
        if public:
            sections = await self._repo.list_sections(app_id)
            live = [
                workflow_id
                for _, workflow_id in sections
                if await self._is_live(workflow_id, account_id)
            ]
            if not live:
                raise NothingToListError(
                    "Switch at least one part on before listing this app — an "
                    "install copies a part's live version, and this app has none."
                )
        app = await self._repo.set_public(
            app_id, account_id, public=public, category=category
        )
        if app is None:
            raise AppNotFoundError("App not found")
        return AppOut.model_validate(app)

    async def list_apps(self, *, account_id: str) -> list[AppListItemOut]:
        """Every active app in the account — account membership already decided
        the caller may see them."""
        items: list[AppListItemOut] = []
        for app in await self._repo.list_apps(account_id):
            sections = await self._repo.list_sections(app.id)
            # No early break any more: the loop now records EVERY section's
            # state rather than only whether one was dormant. Same worst case
            # it already had (all sections live), and it is what lets the card
            # say which part is broken instead of only that something is.
            section_rows = [
                AppListSectionOut(
                    id=section.id,
                    name=section.name,
                    is_live=await self._is_live(workflow_id, account_id),
                )
                for section, workflow_id in sections
            ]
            dormant = any(not row.is_live for row in section_rows)
            items.append(
                AppListItemOut(
                    id=app.id,
                    slug=app.slug,
                    name=app.name,
                    description=app.description,
                    icon=app.icon,
                    accent=app.accent,
                    status=app.status,
                    section_count=len(sections),
                    has_dormant_section=dormant,
                    sections=section_rows,
                    # Both already on the row — no extra query.
                    is_installed=app.installed_from is not None,
                    is_published=bool(app.is_public),
                    category=app.category,
                    pinned=bool(app.pinned),
                    version=app.version or 1,
                    updated_at=app.updated_at,
                    created_by=app.created_by,
                    updated_by=app.updated_by,
                )
            )
        return items

    async def update_app(
        self, app_id: str, body: AppUpdate, *, account_id: str, caller: Any = None
    ) -> AppOut:
        """The app's own details. Deliberately NOT a version bump — a version
        says what the app is made of, and renaming it changes nothing about
        that. Which is exactly why it is recorded as activity instead: without
        one of the two, a rename would leave no trace anywhere."""
        before = await self._require_app(app_id, account_id)
        was = {
            "name": before.name,
            "description": before.description,
            "icon": before.icon,
            "accent": before.accent,
        }
        # The slug is deliberately NOT updatable. It is the app's address, and
        # every link anybody has shared to the app is that address — so a rename
        # changes what the app is called and never where it lives.
        app = await self._repo.update_app(
            app_id,
            account_id,
            name=body.name,
            description=body.description,
            icon=body.icon,
            accent=body.accent,
        )
        if app is None:
            raise AppNotFoundError("App not found")
        changed = [
            field
            for field, old_value in was.items()
            if getattr(body, field) is not None and getattr(app, field) != old_value
        ]
        if changed:
            renamed = "name" in changed
            await self._record(
                account_id=account_id,
                action="renamed" if renamed else "updated",
                subject_type="app",
                subject_id=app.id,
                subject_label=app.name,
                summary=(
                    f"Renamed from {was['name']!r} to {app.name!r}"
                    if renamed
                    else f"Changed its {' and '.join(changed)}"
                ),
                app_id=app.id,
                caller=caller,
                details={"changed": changed},
            )
        return AppOut.model_validate(app)

    async def update_section(
        self,
        app_id: str,
        section_id: str,
        body: SectionUpdate,
        *,
        account_id: str,
        caller: Any = None,
    ) -> None:
        """Rename a part, or move it.

        The repository method has always existed and nothing could reach it, so
        the pencil beside a part's name in the wizard edited a field that was
        never sent anywhere. A rename is not a shape change, so it does NOT bump
        the app's version — the same rule the create path already follows.
        """
        app = await self._require_app(app_id, account_id)
        before = next(
            (row for row, _ in await self._repo.list_sections(app_id) if row.id == section_id),
            None,
        )
        # A move goes through `reorder_section`, which renumbers the whole list.
        # Passing `position` to `update_section` set one number and left the
        # displaced section on the same one, so a reorder silently did nothing.
        if body.position is not None and not await self._repo.reorder_section(
            section_id, app_id, body.position
        ):
            raise SectionNotFoundError("Section not found")
        section = await self._repo.update_section(
            section_id, app_id, name=body.name, icon=body.icon
        )
        if section is None:
            raise SectionNotFoundError("Section not found")
        # Same reasoning as `update_app`: no version bump, so the log is the only
        # record that this happened. A reorder is left unlogged on purpose —
        # dragging three parts around would otherwise write three lines nobody
        # wants to read.
        if body.name and before is not None and before.name != section.name:
            await self._record(
                account_id=account_id,
                action="renamed",
                subject_type="app_section",
                subject_id=section.id,
                subject_label=section.name,
                summary=f"{app.name}: {before.name!r} is now {section.name!r}",
                app_id=app_id,
                caller=caller,
            )

    @log_method(level="info")
    async def activate_app(
        self, app_id: str, *, account_id: str, caller: Any = None
    ) -> AppOut:
        """A draft becomes a real app.

        Not the same as switching it ON: its workflows are still drafts and its
        sections still have to publish. This is the moment it stops being
        someone's unfinished business and starts being a thing the account has
        — which is why it is also the first recorded version.
        """
        app = await self._require_app(app_id, account_id)
        if app.status == AppStatus.draft:
            app = await self._promote_draft(app, account_id=account_id, caller=caller)
        return AppOut.model_validate(app)

    async def _promote_draft(self, app: Any, *, account_id: str, caller: Any) -> Any:
        """Draft → active, versioned and logged. Returns the row as it now is."""
        sections = await self._repo.list_sections(app.id)
        if not sections:
            raise NothingToInstallError("Add something to this app first")
        updated = await self._repo.set_status(app.id, account_id, AppStatus.active)
        await self._repo.bump_version(app.id, "activated")
        await self._record(
            account_id=account_id,
            action="switched_on",
            subject_type="app",
            subject_id=app.id,
            subject_label=app.name,
            summary=f"{app.name} was finished and switched on",
            app_id=app.id,
            caller=caller,
            details={"sections": len(sections)},
        )
        return updated if updated is not None else app

    @log_method(level="info")
    async def set_pinned(
        self, app_id: str, *, pinned: bool, account_id: str, caller: Any = None
    ) -> AppOut:
        """Put the app in the team's sidebar, or take it out.

        A DRAFT cannot be pinned: it has no live surface to open, so the nav
        entry would be a dead link — and the fix for a dead link in a sidebar is
        never obvious to the person who did not create it.
        """
        app = await self._require_app(app_id, account_id)
        if pinned and app.status != AppStatus.active:
            raise NothingToInstallError("Switch this app on before pinning it")
        updated = await self._repo.set_pinned(app_id, account_id, pinned)
        if updated is None:
            raise AppNotFoundError("App not found")
        await self._record(
            account_id=account_id,
            action="updated",
            subject_type="app",
            subject_id=app_id,
            subject_label=updated.name,
            summary=f"{updated.name} was {'pinned to' if pinned else 'removed from'} the sidebar",
            app_id=app_id,
            caller=caller,
            details={"pinned": pinned},
        )
        return AppOut.model_validate(updated)

    @log_method(level="info")
    async def list_versions(self, app_id: str, *, account_id: str) -> list[AppVersionOut]:
        await self._require_app(app_id, account_id)
        return [
            AppVersionOut.model_validate(row)
            for row in await self._repo.list_versions(app_id, account_id)
        ]

    @log_method(level="info")
    async def restore_version(
        self, app_id: str, version: int, *, account_id: str
    ) -> AppRestoreOut:
        """Put an app back the way a version says it looked.

        Screens only. A workflow whose live version has moved on since is NOT
        rewound — it is a running automation, and changing what it does because
        someone rolled back a screen is a much larger act than the one they
        asked for. Those parts are named in the response instead.
        """
        await self._require_app(app_id, account_id)
        if await self._repo.get_version(app_id, account_id, version) is None:
            raise AppNotFoundError("No such version of this app")
        moved = await self._repo.restore_version(app_id, account_id, version)
        await self._repo.bump_version(app_id, "restored")
        await self._record(
            account_id=account_id,
            action="restored",
            subject_type="app",
            subject_id=app_id,
            summary=f"Restored to version {version}",
            app_id=app_id,
            details={"version": version, "workflows_moved_on": moved},
        )
        return AppRestoreOut(version=version, workflows_moved_on=moved)

    @log_method(level="info")
    async def archive_app(self, app_id: str, *, account_id: str, caller: Any = None) -> None:
        """Archive a real app; DELETE an unfinished one.

        A draft was never switched on, nothing outside it refers to it, and the
        workflow copies it made exist only because of that build — so throwing
        it away means throwing all of it away. Its workflows go through the
        platform's own delete (teardown, then archive), never a second one
        written here.

        Anything activated is archived exactly as before: it may have run, and a
        run whose app vanished is a record nobody can explain.
        """
        app = await self._require_app(app_id, account_id)
        if app.status != AppStatus.draft:
            await self._repo.archive_app(app_id, account_id)
            await self._record(
                account_id=account_id,
                action="archived",
                subject_type="app",
                subject_id=app_id,
                subject_label=app.name,
                summary=f"{app.name} was archived",
                app_id=app_id,
                caller=caller,
            )
            return

        for section, workflow_id in await self._repo.list_sections(app_id):
            if workflow_id and self._publisher is not None:
                try:
                    await self._publisher.discard(workflow_id, caller=caller)
                except Exception:  # noqa: BLE001 — one stuck copy must not strand the draft
                    log.warning(
                        "draft_workflow_discard_failed",
                        section_id=section.id,
                        workflow_id=workflow_id,
                    )
        await self._repo.delete_app(app_id, account_id)
        await self._record(
            account_id=account_id,
            action="deleted",
            subject_type="app",
            subject_id=app_id,
            subject_label=app.name,
            summary=f"{app.name} was deleted before it was ever switched on",
            app_id=app_id,
            caller=caller,
        )

    # ── Sections ────────────────────────────────────────────────────────────

    @log_method(level="info")
    async def add_section(
        self,
        app_id: str,
        body: SectionCreate,
        *,
        account_id: str,
        role: str,
        can_manage: bool,
        caller: Any = None,
    ) -> AppViewOut:
        await self._require_app(app_id, account_id)
        new_section = await self._new_section(body, caller)
        workflow_id = new_section.workflow_id
        section = await self._repo.add_section(app_id=app_id, new_section=new_section)
        if workflow_id:
            await self._enqueue_design(
                section.id, section.name, account_id=account_id, workflow_id=workflow_id
            )
        # A part added is a shape change. Renaming one, or moving it, is not —
        # those are audited on the row and nothing about what the app DOES
        # changed.
        await self._repo.bump_version(app_id, "sections_changed")
        await self._record(
            account_id=account_id,
            action="added_section",
            subject_type="section",
            subject_id=section.id,
            subject_label=section.name,
            summary=f"{section.name} was added",
            app_id=app_id,
            workflow_id=workflow_id,
            caller=caller,
        )
        return await self.get_view(app_id, account_id=account_id, role=role, can_manage=can_manage)

    async def replace_planned_sections(
        self,
        app_id: str,
        sections: list[SectionCreate],
        *,
        account_id: str,
        caller: Any = None,
    ) -> None:
        """A re-proposed plan: the draft's PLANNED sections become these. Built
        sections are never touched — only rows that were still a proposal."""
        await self._require_app(app_id, account_id)
        for section, feed in await self._repo.list_sections(app_id):
            if feed is None and str(section.design_status) == "planned":
                await self._repo.remove_section(section.id, app_id)
        for section in sections:
            await self._repo.add_section(
                app_id=app_id, new_section=await self._new_section(section, caller)
            )

    async def bind_planned_section(
        self,
        app_id: str,
        *,
        section_name: str,
        workflow_id: str,
        account_id: str,
        caller: Any = None,
    ) -> str | None:
        """A part just built fills the PLANNED section of the same name — the
        row the person accepted keeps its id and place. Returns the section id,
        or None when no planned section by that name exists (the caller then
        appends a new section as it always did)."""
        await self._require_app(app_id, account_id)
        planned = [
            section
            for section, feed in await self._repo.list_sections(app_id)
            if feed is None
            and str(section.design_status) == "planned"
            and section.name.strip().lower() == section_name.strip().lower()
        ]
        if not planned:
            return None
        section = await self._repo.bind_section_source(
            section_id=planned[0].id, workflow_id=workflow_id
        )
        if section is None:
            return None
        await self._enqueue_design(
            section.id, section.name, account_id=account_id, workflow_id=workflow_id
        )
        await self._repo.bump_version(app_id, "sections_changed")
        await self._record(
            account_id=account_id,
            action="built_section",
            subject_type="section",
            subject_id=section.id,
            subject_label=section.name,
            summary=f"{section.name} was built",
            app_id=app_id,
            workflow_id=workflow_id,
            caller=caller,
        )
        return section.id

    @log_method(level="info")
    async def remove_section(
        self, app_id: str, section_id: str, *, account_id: str, caller: Any = None
    ) -> None:
        """Blocked while a run is in flight — a pending run must never lose the
        section that explains it (FAILURE_MODES A5)."""
        await self._require_app(app_id, account_id)
        section = await self._repo.get_section(section_id, app_id)
        if section is None:
            raise SectionNotFoundError("Section not found")
        workflow_id = await self._repo.section_workflow_id(section_id)
        if await self._has_in_flight_run(workflow_id, account_id):
            raise SectionBusyError("This section has a run in flight — wait for it to finish")
        if await self._has_pending_work(workflow_id, account_id):
            # Block rather than carry: a pending approval whose section vanished
            # is a question nobody can answer and nothing can resume.
            raise SectionBusyError(
                "Someone is still waiting on this section — answer that first"
            )
        await self._repo.remove_section(section_id, app_id)
        # The version is recorded AFTER the removal, so going back to the one
        # before it is what brings the part back.
        await self._repo.bump_version(app_id, "sections_changed")
        await self._record(
            account_id=account_id,
            action="removed_section",
            subject_type="section",
            subject_id=section_id,
            subject_label=section.name,
            summary=f"{section.name} was removed",
            app_id=app_id,
            workflow_id=workflow_id,
            caller=caller,
        )

    async def _has_pending_work(self, workflow_id: str | None, account_id: str) -> bool:
        if not workflow_id or self._interactions is None:
            return False
        return any(
            str(row.get("workflow_id") or "") == workflow_id
            for row in await self._interactions.list_pending(account_id)
        )

    async def _has_in_flight_run(self, workflow_id: str | None, account_id: str) -> bool:
        if not workflow_id or self._run_read is None:
            return False
        rows = await self._run_read.list_runs(
            workflow_id=workflow_id,
            account_id=account_id,
            status=None,
            limit=SECTION_RUN_LIMIT,
            cursor=None,
        )
        return any(str(row.status) in _IN_FLIGHT for row in rows)

    # ── The view ────────────────────────────────────────────────────────────

    async def get_view(
        self, app_id: str, *, account_id: str, role: str, can_manage: bool
    ) -> AppViewOut:
        app = await self._require_app(app_id, account_id)
        next_runs = await self._next_run_by_workflow(account_id)
        rows = await self._repo.list_sections(app.id)
        kinds = await self._repo.section_kinds(app.id)
        sections = [
            await self._section_view(
                section, workflow_id, account_id, next_runs, kinds.get(section.id)
            )
            for section, workflow_id in rows
        ]
        workflow_ids = [workflow_id for _, workflow_id in rows if workflow_id]
        by_day = await self._repo.run_counts_by_day(workflow_ids, days=TREND_DAYS)
        trend = _trend_series(by_day, days=TREND_DAYS)
        return AppViewOut(
            id=app.id,
            slug=app.slug,
            name=app.name,
            description=app.description,
            icon=app.icon,
            accent=app.accent,
            status=app.status,
            spec=app.spec,
            role=role,
            can_run=True,
            can_manage=can_manage,
            sections=sections,
            tiles=_app_tiles(sections, trend),
            trend=trend,
        )

    async def get_view_by_slug(
        self, slug: str, *, account_id: str, role: str, can_manage: bool
    ) -> AppViewOut:
        app = await self._repo.get_app_by_slug(slug, account_id)
        if app is None:
            raise AppNotFoundError("App not found")
        return await self.get_view(
            app.id, account_id=account_id, role=role, can_manage=can_manage
        )

    async def _section_view(
        self,
        section: Any,
        workflow_id: str | None,
        account_id: str,
        next_runs: dict[str, datetime],
        kind: str | None = None,
    ) -> SectionViewOut:
        """A section is its spec plus its rows.

        A row IS a run, read through the section's one lens — but nothing of
        the run reaches the renderer: no run id, no step name, no status word.
        The projection happens here so history is never baked into storage.
        """
        page = await self._section_page(section.id, account_id=account_id)
        live = await self._live_workflow(workflow_id, account_id)
        return SectionViewOut(
            id=section.id,
            name=section.name,
            icon=section.icon,
            position=section.position,
            kind=kind or "workflow",
            design_status=str(section.design_status),
            design_error=section.design_error,
            needs_review=bool(section.needs_review),
            spec=section.spec,
            is_live=live is not None,
            dormant_reason=self._dormant_reason(section) if live is None else None,
            rows=page.rows,
            total_rows=page.total,
            attention_rows=page.attention,
            next_run_at=next_runs.get(workflow_id or ""),
            is_automatic=_is_automatic(live),
            stage_tiles=page.stage_tiles,
            next_cursor=page.next_cursor,
        )

    # ── Rows: the transformer's consumers ───────────────────────────────────
    #
    # Three callers, one projection. The view embeds the FIRST page (an RSC
    # render is one round trip); `section_rows_page` continues it — pagination
    # re-reads one section's runs, never the whole view and never the tiles;
    # `section_row_detail` expands one row into its milestone timeline.

    async def section_rows_page(
        self,
        app_id: str,
        section_id: str,
        *,
        account_id: str,
        cursor: str | None,
    ) -> RowsPageOut:
        await self._require_app(app_id, account_id)
        section = await self._repo.get_section(section_id, app_id)
        if section is None:
            raise SectionNotFoundError("Section not found")
        page = await self._section_page(
            section_id, account_id=account_id, cursor=cursor, with_tiles=False
        )
        return RowsPageOut(rows=page.rows, next_cursor=page.next_cursor)

    async def section_row_detail(
        self, app_id: str, section_id: str, ref: str, *, account_id: str
    ) -> RowDetailOut:
        """One row, expanded: the record plus every milestone the lens declares,
        each done / failed / upcoming. Structure from the lens, completion from
        the run — a step name never crosses this boundary."""
        await self._require_app(app_id, account_id)
        section = await self._repo.get_section(section_id, app_id)
        if section is None:
            raise SectionNotFoundError("Section not found")
        transform_row = await self._repo.transformer_for(section_id)
        if transform_row is None:
            raise SectionNotFoundError("Row not found")
        transformer = Transformer.model_validate(transform_row.transform)
        # A store-backed section's rows live in the store, so the row is read
        # there; its timeline is what the runs did to it, not what made it.
        if transformer.store is not None and self._store is not None:
            try:
                row = await self._store.get_row(
                    transformer.store.location, ref, account_id=account_id
                )
            except StoreUnavailable as exc:
                # A store that cannot be read is not a missing row.
                log.warning(
                    "store_row_unavailable",
                    connector=transformer.store.location.connector,
                    reason=str(exc),
                )
                raise SectionNotFoundError(str(exc)) from None
            if row is None:
                raise SectionNotFoundError("Row not found")
            states = await _run_states(self._repo, transformer, section_id)
            return RowDetailOut(
                record=_store_record(transformer.store, row, states), timeline=[]
            )
        workflow_ids = await self._repo.section_workflow_ids(section_id)
        run = await self._repo.section_run(
            ref, workflow_ids=workflow_ids, account_id=account_id
        )
        if run is None:
            raise SectionNotFoundError("Row not found")
        record = self._record_of(transformer, run)
        if record is None:
            raise SectionNotFoundError("Row not found")
        return RowDetailOut(
            record=record,
            timeline=[
                TimelineEntryOut.model_validate(entry)
                for entry in timeline_of(transformer, run)
            ],
        )

    # ── Sources: the grammar's data model, resolved server-side (§4.2) ──────

    async def section_records(
        self,
        app_id: str,
        section_id: str,
        *,
        account_id: str,
        user_id: str,
        cursor: str | None,
        state: dict[str, Any],
        sort: str | None,
        limit: int | None,
        source: str | None,
    ) -> RowsPageOut:
        """The named `records` source (default: the first one) with its where[]
        applied over the section's rows, `$state` bound from the request."""
        section = await self._section(app_id, section_id, account_id)
        declared = await self._declared_sources(section)
        picked = declared.get(source) if source else next(
            (s for s in declared.values() if s.kind == "records"), None
        )
        if source and (picked is None or picked.kind != "records"):
            raise SectionNotFoundError(f"No records source named {source!r}")
        data = await self._section_data(section, account_id=account_id)
        result = await resolve_one(
            picked or Records(kind="records"),
            load=lambda name: self._load_section(name, section, data, app_id, account_id),
            state=state,
            clock=Clock.at(await self._tz_for(user_id)),
            page=Page(cursor=cursor, sort=_parse_sort(sort), limit=limit),
        )
        return RowsPageOut(rows=result.rows or [], next_cursor=result.next_cursor, error=result.error)

    async def resolve_sources(
        self,
        app_id: str,
        *,
        account_id: str,
        user_id: str,
        names: list[str],
        section_id: str | None,
        state: dict[str, Any],
    ) -> SourcesOut:
        """Every named source of a section page (or the app overview), final."""
        app = await self._require_app(app_id, account_id)
        if section_id:
            section = await self._section(app_id, section_id, account_id)
            declared = await self._declared_sources(section)
            data = await self._section_data(section, account_id=account_id)
        else:
            section, data = None, None
            declared = _parse_sources(((app.spec or {}).get("overview") or {}).get("sources") or {})
        wanted = {name: declared[name] for name in names if name in declared}
        results = await resolve(
            wanted,
            load=lambda name: self._load_section(name, section, data, app_id, account_id),
            state=state,
            clock=Clock.at(await self._tz_for(user_id)),
        )
        for name in names:
            results.setdefault(name, SourceResultOut(kind="unknown", error=f"No source named {name!r}"))
        return SourcesOut(sources=results)

    async def record_history(
        self, app_id: str, ref: str, *, section_id: str, account_id: str
    ) -> HistoryOut:
        """Every run that touched this record, oldest first (§4.5)."""
        section = await self._section(app_id, section_id, account_id)
        transform_row = await self._repo.transformer_for(section_id)
        if transform_row is None:
            raise SectionNotFoundError("Row not found")
        transformer = Transformer.model_validate(transform_row.transform)
        workflow_ids = await self._repo.section_workflow_ids(section_id)
        if transformer.store is not None and self._store is not None:
            try:
                row = await self._store.get_row(transformer.store.location, ref, account_id=account_id)
            except StoreUnavailable as exc:
                return HistoryOut(error=str(exc))
            if row is None:
                raise SectionNotFoundError("Row not found")
            subject = _store_record(transformer.store, row).subject
        else:
            run = await self._repo.section_run(ref, workflow_ids=workflow_ids, account_id=account_id)
            projected = row_of(transformer, run) if run is not None else None
            if projected is None:
                raise SectionNotFoundError("Row not found")
            subject = projected.subject_key
        runs, _, _ = await self._repo.section_runs(workflow_ids, limit=SOURCE_SCAN_LIMIT)
        return HistoryOut(events=history(runs, transformer, subject=subject, part=section.name))

    async def record_related(
        self, app_id: str, ref: str, *, section_id: str, account_id: str, user_id: str
    ) -> RelatedOut:
        """The rows of every section that belongs to this record (§7).

        Which sections those are is the open section's `detail.related`; HOW
        they are tied to it is the link each of them declares. Read-only.
        """
        section = await self._section(app_id, section_id, account_id)
        spec = _spec_of(section)
        names = list(spec.detail.related) if spec is not None and spec.detail else []
        if not names:
            return RelatedOut()
        by_name = {s.name: s for s, _ in await self._repo.list_sections(app_id)}
        owner = await self._section_data(section, account_id=account_id)
        record = next((row for row in owner.rows if row.ref == ref), None)
        if record is None and not owner.error:
            raise SectionNotFoundError("Row not found")
        clock = Clock.at(await self._tz_for(user_id))
        groups: list[RelatedGroupOut] = []
        for name in names:
            other = by_name.get(name)
            if other is None:
                continue
            data = await self._load_section(name, section, owner, app_id, account_id)

            async def load(wanted: str | None, _other: SectionData | None = data) -> SectionData | None:
                return owner if wanted is None else _other

            result = await resolve_one(
                Related(kind="related", section=name),
                load=load,
                state={},
                clock=clock,
                record=record,
            )
            groups.append(
                RelatedGroupOut(
                    section=other.id,
                    name=name,
                    entity=(data.facts.entity if data and data.facts else "record"),
                    rows=result.rows or [],
                    error=owner.error or result.error,
                )
            )
        return RelatedOut(groups=groups)

    # ── Comments: ours, not the customer's store (§4.5) ─────────────────────

    async def list_comments(
        self, app_id: str, ref: str, *, section_id: str, account_id: str, user_id: str
    ) -> CommentsOut:
        """One record's thread, oldest first. The record key is opaque and may
        belong to a store we cannot reach right now, so the thread never
        depends on the record being readable."""
        await self._section(app_id, section_id, account_id)
        rows = await self._repo.list_comments(section_id, ref)
        return CommentsOut(comments=[_comment_out(row, user_id) for row in rows])

    async def add_comment(
        self,
        app_id: str,
        ref: str,
        body: CommentCreate,
        *,
        section_id: str,
        account_id: str,
        user_id: str,
    ) -> CommentOut:
        await self._section(app_id, section_id, account_id)
        text = body.body.strip()
        if not text:
            raise InvalidInput("A note needs some words")
        row = await self._repo.add_comment(
            section_id=section_id, record_key=ref, body=text, user_id=user_id
        )
        return _comment_out(row, user_id)

    async def delete_comment(
        self, app_id: str, comment_id: str, *, account_id: str, user_id: str
    ) -> None:
        """The author's own only — nobody edits or deletes someone else's."""
        await self._require_app(app_id, account_id)
        comment = await self._repo.get_comment(comment_id)
        if comment is None or await self._repo.get_section(comment.section_id, app_id) is None:
            raise CommentNotFoundError("Note not found")
        if comment.created_by != user_id:
            raise NotYourCommentError("Only the person who wrote a note can delete it")
        if not await self._repo.delete_comment(comment_id, user_id=user_id):
            raise CommentNotFoundError("Note not found")

    async def _section(self, app_id: str, section_id: str, account_id: str) -> Any:
        await self._require_app(app_id, account_id)
        section = await self._repo.get_section(section_id, app_id)
        if section is None:
            raise SectionNotFoundError("Section not found")
        return section

    async def _load_section(
        self, name: str | None, owner: Any, owner_data: SectionData | None, app_id: str, account_id: str
    ) -> SectionData | None:
        """The owning section's rows, or another section of the app by name."""
        if name is None or (owner is not None and name == owner.name):
            return owner_data
        sections = await self._repo.list_sections(app_id)
        match = next((s for s, _ in sections if s.name == name), None)
        return await self._section_data(match, account_id=account_id) if match else None

    async def _section_data(self, section: Any, *, account_id: str) -> SectionData:
        """Rows from the store (cached 60 s per store) or the newest runs.

        ponytail: bounded by SOURCE_SCAN_LIMIT rows / runs read in one go.
        """
        transform_row = await self._repo.transformer_for(section.id)
        if transform_row is None:
            return SectionData(name=section.name, facts=None)
        transformer = Transformer.model_validate(transform_row.transform)
        facts = _facts_of(section, transformer)
        if transformer.store is not None and self._store is not None:
            try:
                rows, _ = await self._store.list_rows(
                    transformer.store.location, account_id=account_id, cursor=None, limit=SOURCE_SCAN_LIMIT
                )
            except StoreUnavailable as exc:
                return SectionData(name=section.name, facts=facts, error=str(exc))
            states = await _run_states(self._repo, transformer, section.id)
            return SectionData(
                name=section.name,
                facts=facts,
                rows=[_store_record(transformer.store, r, states) for r in rows],
                key_stable=await self._store.key_stable(transformer.store.location.connector),
            )
        workflow_ids = await self._repo.section_workflow_ids(section.id)
        runs, _, _ = await self._repo.section_runs(workflow_ids, limit=SOURCE_SCAN_LIMIT)
        records = [record for run in runs if (record := self._record_of(transformer, run)) is not None]
        return SectionData(name=section.name, facts=facts, rows=records)

    async def _declared_sources(self, section: Any) -> dict[str, Any]:
        """The section spec's `sources`; a section that authored none gets the
        default layout's (§10), so every existing app answers."""
        declared = _parse_sources((section.spec or {}).get("sources") or {})
        if declared:
            return declared
        transform_row = await self._repo.transformer_for(section.id)
        spec = _spec_of(section)
        if transform_row is None or spec is None:
            return {}
        transformer = Transformer.model_validate(transform_row.transform)
        return dict(default_interface(spec, transformer, part=section.name).sources)

    async def _tz_for(self, user_id: str) -> ZoneInfo:
        """The caller's profile timezone; UTC when unknown."""
        if self._profiles is None:
            return ZoneInfo("UTC")
        try:
            me = await self._profiles.get_me(user_id)
            return ZoneInfo(str(me.profile.timezone))
        except Exception:  # noqa: BLE001 — a bad or missing profile means UTC, not a 500
            return ZoneInfo("UTC")

    async def app_activity(
        self, app_id: str, *, account_id: str, limit: int = 40
    ) -> list[ActivityEntryOut]:
        """What has happened in this app lately, newest first.

        Two sources, one list, because a reader does not think in sources:

        * `product_app_run` — the app DOING its work. Every run, including the
          ones a schedule started, which is most of them.
        * `activity_event` — a person MAKING A DECISION. Switching a section on,
          approving something, changing what it does.

        Both are needed and neither is redundant: the activity log deliberately
        does not record scheduled or triggered runs (it is for decisions), and a
        run row deliberately holds no actor. Merged here rather than at write
        time so each keeps the retention it was designed for — runs forever,
        events on their own clock.
        """
        await self._require_app(app_id, account_id)
        sections = await self._repo.list_sections(app_id)
        by_workflow = {
            workflow_id: section
            for section, workflow_id in sections
            if workflow_id is not None
        }

        entries: list[ActivityEntryOut] = []
        runs = await self._repo.app_runs(list(by_workflow), limit=limit)
        lenses: dict[str, Transformer | None] = {}
        for run, workflow_id in runs:
            section = by_workflow[workflow_id]
            if section.id not in lenses:
                row = await self._repo.transformer_for(section.id)
                lenses[section.id] = (
                    Transformer.model_validate(row.transform) if row else None
                )
            entries.append(self._run_entry(run, section, lenses[section.id]))

        if self._activity is not None:
            for event in await self._activity.list(
                account_id=account_id, app_id=app_id, limit=limit
            ):
                section = by_workflow.get(event.workflow_id or "")
                entries.append(
                    ActivityEntryOut(
                        id=event.id,
                        kind="decision",
                        summary=event.summary,
                        at=event.created_at,
                        section_id=section.id if section else None,
                        section_name=section.name if section else None,
                        actor_user_id=event.actor_user_id,
                        actor_label=event.actor_label,
                    )
                )

        entries.sort(key=lambda entry: entry.at, reverse=True)
        return entries[:limit]

    @staticmethod
    def _run_entry(
        run: Any, section: Any, transformer: Transformer | None
    ) -> ActivityEntryOut:
        """One run as one line of the app's story.

        The sentence names the SECTION and, when the lens can resolve it, what
        the run was about — "GST number verification · 29AAAAA0000A1Z5". Falling
        back to the section name alone is the honest floor: a run whose subject
        does not resolve still happened, and hiding it would leave a gap in the
        history for the exact runs most worth looking at.
        """
        row = row_of(transformer, run) if transformer else None
        subject = row.doc.get("title") or row.subject_key if row else None
        return ActivityEntryOut(
            id=run.id,
            kind="run",
            summary=f"{section.name} · {subject}" if subject else section.name,
            at=run.finished_at or run.started_at,
            state=row.state if row else state_of(run, run_facts_of(run)),
            section_id=section.id,
            section_name=section.name,
            steps=[
                TimelineEntryOut.model_validate(entry)
                for entry in (timeline_of(transformer, run) if transformer else [])
            ],
        )

    @staticmethod
    def _dormant_reason(section: Any) -> str:
        """Why this section is not running, in the words of what to do next.

        "Paused" and "no longer published" were both wrong for the common case:
        a section nobody ever finished setting up was never running, so nothing
        paused it and nothing was un-published. `unpublished` design status is
        exactly that case — the design never ran because there was never a live
        version to design against.
        """
        # A PHRASE, not a sentence: this lands in a table cell as often as in
        # prose, and a full stop mid-column reads like a typo. Callers that
        # need a sentence add their own punctuation.
        if str(section.design_status) == "unpublished":
            return "Not switched on yet"
        if str(section.design_status) == "planned":
            return "Not built yet"
        return "Switched off"

    async def _section_page(
        self,
        section_id: str,
        *,
        account_id: str,
        cursor: str | None = None,
        with_tiles: bool = True,
    ) -> _SectionPage:
        """This section's rows: from the store it keeps records in when its lens
        has a `store` half, otherwise its runs read through the lens.

        Undesigned section (no lens yet) ⇒ no rows, not an error: the screen
        already says it is still being set up. A run whose subject does not
        resolve is skipped rather than shown under an invented key — same rule
        the write-time model used, applied at read.
        """
        transform_row = await self._repo.transformer_for(section_id)
        if transform_row is None:
            return _SectionPage()
        transformer = Transformer.model_validate(transform_row.transform)
        if transformer.store is not None and self._store is not None:
            return await self._store_page(
                transformer,
                section_id=section_id,
                account_id=account_id,
                cursor=cursor,
                with_tiles=with_tiles,
            )
        before = decode_cursor(cursor) if cursor is not None else None
        if cursor is not None and before is None:
            raise UnrecognisedCursorError("Unrecognised cursor")
        workflow_ids = await self._repo.section_workflow_ids(section_id)
        runs, total, attention = await self._repo.section_runs(
            workflow_ids, limit=SECTION_ROW_LIMIT, before=before
        )
        records: list[AppRecordOut] = []
        skipped = 0
        for run in runs:
            record = self._record_of(transformer, run)
            if record is None:
                skipped += 1
                continue
            records.append(record)
        tiles = (
            [
                StageTileOut.model_validate(tile)
                for tile in stage_tiles(
                    transformer, await self._repo.stage_counts(workflow_ids)
                )
            ]
            if with_tiles
            else []
        )
        # A full page means there may be more; the cursor is the last RUN seen
        # (skipped ones included), or the keyset would re-fetch them forever.
        next_cursor = (
            _encode_cursor(runs[-1].started_at, runs[-1].run_id)
            if len(runs) == SECTION_ROW_LIMIT
            else None
        )
        # A tile must never claim rows the table cannot show. The SQL count sees
        # every run; a run whose subject does not resolve is skipped at render,
        # so the count is corrected by what this page dropped.
        #
        # ponytail: exact only while the page holds everything (the common case
        # — a section with more runs than one page shows an over-count by
        # however many later pages skip). Making it exact for every page means
        # transforming the whole history on every view, which is the cost this
        # design exists to avoid. Revisit if unresolvable subjects stop being
        # a symptom of a mismatched lens and start being normal.
        return _SectionPage(
            rows=records,
            total=max(total - skipped, len(records)),
            attention=attention,
            stage_tiles=tiles,
            next_cursor=next_cursor,
        )

    async def _store_page(
        self,
        transformer: Transformer,
        *,
        section_id: str,
        account_id: str,
        cursor: str | None,
        with_tiles: bool,
    ) -> _SectionPage:
        """Rows straight from the keeps-store. A store that cannot be read is an
        empty page with the reason logged — never a crash and never a trace."""
        if cursor is not None and not cursor.isdigit():
            raise UnrecognisedCursorError("Unrecognised cursor")
        assert self._store is not None and transformer.store is not None
        store = transformer.store
        try:
            rows, next_cursor = await self._store.list_rows(
                store.location, account_id=account_id, cursor=cursor, limit=SECTION_ROW_LIMIT
            )
        except StoreUnavailable as exc:
            log.warning(
                "store_rows_unavailable", connector=store.location.connector, reason=str(exc)
            )
            return _SectionPage()
        states = await _run_states(self._repo, transformer, section_id)
        records = [_store_record(store, row, states) for row in rows]
        tiles: list[StageTileOut] = []
        if with_tiles and store.stage:
            # Counted over the fetched rows, in first-seen order.
            counts: dict[str, int] = {}
            for record in records:
                if record.stage:
                    counts[record.stage] = counts.get(record.stage, 0) + 1
            tiles = [StageTileOut(label=label, count=n) for label, n in counts.items()]
        return _SectionPage(
            rows=records, total=len(records), stage_tiles=tiles, next_cursor=next_cursor
        )

    @staticmethod
    def _record_of(transformer: Transformer, run: Any) -> AppRecordOut | None:
        row = row_of(transformer, run)
        if row is None:
            return None
        fields = row.doc.get("fields")
        return AppRecordOut(
            ref=str(run.run_id),
            subject=row.subject_key,
            title=_text(row.doc.get("title")),
            stage=_text(row.doc.get("stage")),
            stage_label=_text(row.doc.get("stage_label")),
            state=row.state,
            updated_at=run.finished_at or run.started_at,
            fields=fields if isinstance(fields, dict) else {},
        )

    async def _live_workflow(self, workflow_id: str | None, account_id: str) -> Any | None:
        if not workflow_id or self._workflow_read is None:
            return None
        return await self._workflow_read.get_live(workflow_id, account_id)

    async def _is_live(self, workflow_id: str | None, account_id: str) -> bool:
        return await self._live_workflow(workflow_id, account_id) is not None

    async def _has_draft(self, workflow_id: str | None, account_id: str) -> bool:
        """Unpublished edits waiting on a section's workflow.

        Missing on older read doubles, so absence means "no draft" rather than
        an error: a publish must never fail because the reader is thin."""
        if not workflow_id or self._workflow_read is None:
            return False
        check = getattr(self._workflow_read, "has_pending_draft", None)
        if check is None:
            return False
        return bool(await check(workflow_id, account_id))

    async def _next_run_by_workflow(self, account_id: str) -> dict[str, datetime]:
        """The scheduler has no by-workflow query, so read the account's
        schedules once per view and index them here."""
        if self._schedules is None:
            return {}
        try:
            rows = await self._schedules.list_schedules(
                account_id, status=None, limit=200, offset=0
            )
        except Exception:  # noqa: BLE001 — a schedule read must never fail the view
            log.warning("app_view_schedule_read_failed", account_id=account_id)
            return {}
        out: dict[str, datetime] = {}
        for row in rows:
            next_fire = getattr(row, "next_fire_at", None)
            workflow_id = getattr(row, "workflow_id", None)
            if workflow_id and next_fire and workflow_id not in out:
                out[workflow_id] = next_fire
        return out

    # ── Commands ────────────────────────────────────────────────────────────

    @log_method(level="info")
    async def run_section(
        self,
        app_id: str,
        section_id: str,
        *,
        inputs: dict[str, Any] | None,
        idempotency_key: str | None,
        account_id: str,
        user_id: str,
    ) -> RunAcceptedOut:
        await self._require_app(app_id, account_id)
        section = await self._repo.get_section(section_id, app_id)
        if section is None:
            raise SectionNotFoundError("Section not found")
        workflow_id = await self._repo.section_workflow_id(section_id)
        if not workflow_id or not await self._is_live(workflow_id, account_id):
            raise SectionDormantError("This section's workflow is not published")
        if self._run_trigger is None:  # pragma: no cover — wiring guard
            raise SectionDormantError("Run trigger is unavailable")
        key = idempotency_key or f"run:app:{new_id('event')}"
        await self._run_trigger.trigger_run(
            account_id=account_id,
            workflow_id=workflow_id,
            input_json=inputs,
            trigger_source="manual",
            idempotency_key=key,
            user_id=user_id,
        )
        # A PERSON pressed run. Scheduled and triggered runs are not recorded:
        # every run already has a row in the run tables, and a feed that logged
        # all of them would bury the decisions it exists to show.
        await self._record(
            account_id=account_id,
            action="run_started",
            subject_type="section",
            subject_id=section_id,
            subject_label=section.name,
            summary=f"{section.name} was run by hand",
            app_id=app_id,
            workflow_id=workflow_id,
            actor_user_id=user_id,
            details={"idempotency_key": key},
        )
        return RunAcceptedOut(section_id=section_id, workflow_id=workflow_id, idempotency_key=key)

    # ── The one action endpoint (INTERFACE_SPEC_V2 §4.4) ────────────────────

    @log_method(level="info")
    async def perform_action(
        self, app_id: str, body: ActionRequest, *, account_id: str, user_id: str
    ) -> ActionOut:
        """Execute one press. The section's own spec is the allowlist, the same
        key never acts twice, and every refusal is a sentence, not a 4xx."""
        app = await self._require_app(app_id, account_id)
        section = (
            await self._section(app_id, body.section_id, account_id) if body.section_id else None
        )
        seen_key = f"{app_id}:{body.section_id or ''}:{body.idempotency_key}"
        if (answered := self._seen.get(seen_key)) is not None:
            return answered

        if section is not None:
            interface, facts, target = await self._section_interface(section)
        else:
            interface, facts, target = _overview_interface(app), None, None
        if body.action in BROWSER_ONLY:
            return ActionOut(ok=False, message="That one happens in the browser.")
        binding = permitted(interface, body.action, body.params, bulk=body.records is not None)
        if binding is None:
            return ActionOut(ok=False, message="That isn't something this app can do.")

        common: dict[str, Any] = {
            "params": body.params,
            "facts": facts,
            "store": self._store,
            "target": target,
            "account_id": account_id,
            "run_part": lambda part, inputs, suffix: self._run_part(
                app_id, part, inputs, key=body.idempotency_key + suffix,
                account_id=account_id, user_id=user_id,
            ),
            "answer": lambda interaction_id, response: self._answer(
                interaction_id, response, account_id=account_id
            ),
        }
        if body.records is not None or is_bulk(binding):
            if not body.records:
                return ActionOut(ok=False, message="Nothing was picked, so nothing happened.")
            result = await dispatch_many(
                body.action, records=body.records, binding=binding, **common
            )
        else:
            result = await dispatch(body.action, record=body.record, **common)
        self._seen.put(seen_key, result)
        return result

    async def _section_interface(
        self, section: Any
    ) -> tuple[Interface | None, SectionFacts | None, TransformStore | None]:
        """The section's stored interface (or its default), the facts its
        actions are checked against, and the store they may write."""
        transform_row = await self._repo.transformer_for(section.id)
        spec = _spec_of(section)
        if transform_row is None or spec is None:
            return None, None, None
        transformer = Transformer.model_validate(transform_row.transform)
        facts = section_facts(spec, transformer, name=section.name)
        raw = section.spec or {}
        if raw.get("layout"):
            try:
                interface = Interface.model_validate(
                    {"sources": raw.get("sources") or {}, "layout": raw["layout"],
                     "detail": raw.get("detail")}
                )
            except ValidationError:
                interface = None
        else:
            interface = default_interface(spec, transformer, part=section.name)
        return interface, facts, transformer.store

    async def _run_part(
        self, app_id: str, part: str, inputs: dict[str, Any], *,
        key: str, account_id: str, user_id: str,
    ) -> str:
        """A named part is a section of THIS app; a part with no live version is
        tried against its draft, exactly as the run page's `trial` does."""
        sections = await self._repo.list_sections(app_id)
        match = next(((s, wid) for s, wid in sections if s.name == part and wid), None)
        if match is None:
            raise Refused(f"{part} isn't a part of this app.")
        if self._run_trigger is None:  # pragma: no cover — wiring guard
            raise Refused("Running is unavailable right now.")
        section, workflow_id = match
        run_id = await self._run_trigger.trigger_run(
            account_id=account_id,
            workflow_id=str(workflow_id),
            input_json=inputs,
            trigger_source="manual",
            idempotency_key=key,
            user_id=user_id,
            trial=not await self._is_live(workflow_id, account_id),
        )
        await self._record(
            account_id=account_id,
            action="run_started",
            subject_type="section",
            subject_id=section.id,
            subject_label=section.name,
            summary=f"{section.name} was run by hand",
            app_id=app_id,
            workflow_id=str(workflow_id),
            actor_user_id=user_id,
            details={"idempotency_key": key},
        )
        return run_id

    async def _answer(
        self, interaction_id: str, response: dict[str, Any], *, account_id: str
    ) -> None:
        if self._interactions is None:  # pragma: no cover — wiring guard
            raise Refused("Answering is unavailable right now.")
        await self._interactions.complete(interaction_id, account_id, response)


def _screen_inventory(interface: Interface) -> list[str]:
    """What is on the screen now, one line per block — so a screen edit can
    name the real ids instead of guessing them."""
    layout = interface.layout
    lines: list[str] = []

    def walk(eid: str, depth: int) -> None:
        el = layout.elements.get(eid)
        if el is None:
            return
        # Its props as they stand, minus the row actions — an edit that renames
        # a prop it guessed at is the failure this line prevents.
        props = getattr(el, "props", None)
        shown = {
            k: v for k, v in (props.model_dump(by_alias=True, exclude_none=True) if props else {}).items()
            if k != "actions"
        }
        lines.append(f"{'  ' * depth}{eid} · {el.type}{f' · {json.dumps(shown)}' if shown else ''}")
        for child in getattr(el, "children", []) or []:
            walk(child, depth + 1)

    walk(layout.root, 0)
    return lines


def _overview_interface(app: Any) -> Interface | None:
    """The app home's composed layout, when it has one."""
    overview = (app.spec or {}).get("overview")
    try:
        return Interface.model_validate(overview) if overview else None
    except ValidationError:
        return None


@dataclass(frozen=True)
class _SectionPage:
    """One projected page of a section, plus what its tiles need."""

    rows: list[AppRecordOut] = dataclass_field(default_factory=list)
    total: int = 0
    attention: int = 0
    stage_tiles: list[StageTileOut] = dataclass_field(default_factory=list)
    next_cursor: str | None = None


#: `~` never appears in an ISO timestamp or a run id, so the split is exact.
_CURSOR_SEP = "~"


def _encode_cursor(at: datetime, run_id: str) -> str:
    return f"{at.isoformat()}{_CURSOR_SEP}{run_id}"


def decode_cursor(cursor: str) -> tuple[datetime, str] | None:
    """None for anything malformed — the transport layer decides what that
    means (the router refuses it rather than silently serving page one)."""
    at_raw, sep, run_id = cursor.partition(_CURSOR_SEP)
    if not sep or not run_id:
        return None
    try:
        return datetime.fromisoformat(at_raw), run_id
    except ValueError:
        return None


def _is_automatic(live: Any) -> bool:
    """Whether anything starts this section's work without a person.

    A schedule, a poller or a webhook means rows arrive on their own and a
    manual button would only invite duplicate work; nothing means the screen
    must offer the action itself. Unknowable (no live version) reads False —
    offering the action is the safer wrong answer, since it is refused anyway
    while the workflow is unpublished.
    """
    document = getattr(live, "workflow_json", None)
    if not isinstance(document, dict):
        return False
    return bool(document.get("triggers") or document.get("scheduler"))


def _text(value: Any) -> str | None:
    return str(value) if isinstance(value, str) else None


async def _run_states(
    repo: Any, transformer: Transformer, section_id: str
) -> dict[str, str]:
    """Subject key → the state its latest run left it in. Runs do not make a
    store's rows; they say which of them still want a person."""
    workflow_ids = await repo.section_workflow_ids(section_id)
    if not workflow_ids:
        return {}
    runs, _, _ = await repo.section_runs(workflow_ids, limit=SOURCE_SCAN_LIMIT)
    states: dict[str, str] = {}
    for run in reversed(runs):  # oldest first, so the latest run wins
        projected = row_of(transformer, run)
        if projected is not None and projected.subject_key:
            states[_column_key(projected.subject_key)] = state_of(run, run_facts_of(run))
    return states


def _store_record(
    store: TransformStore, row: StoreRow, states: dict[str, str] | None = None
) -> AppRecordOut:
    """One store row as a business row. Columns match by name, ignoring case
    and spacing, so "Lead name" finds "lead_name"; the row key is the ref."""
    by_name = {_column_key(name): value for name, value in row.fields.items()}
    subject = by_name.get(_column_key(store.key))
    stage = by_name.get(_column_key(store.stage)) if store.stage else None
    shown = str(subject) if subject not in (None, "") else row.key
    return AppRecordOut(
        ref=row.key,
        subject=shown,
        stage=_text(stage),
        stage_label=_text(stage),
        state=(states or {}).get(_column_key(shown), "ok"),
        fields={app: by_name.get(_column_key(col)) for app, col in store.columns.items()},
    )


def _column_key(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


#: Authoring extras the design worker stores beside the spec; not grammar.
_SPEC_EXTRAS = frozenset({"view", "planned", "review_notes"})


def _spec_of(section: Any) -> Any | None:
    """The section's grammar spec. A designed section's stored JSON also carries
    the author's own keys, which the grammar forbids — dropped, not fatal, or
    every designed section would read as having no spec at all."""
    raw = section.spec or {}
    if not raw:
        return None
    try:
        return _SECTION_SPEC.validate_python(raw)
    except ValidationError:
        pass
    try:
        return _SECTION_SPEC.validate_python({k: v for k, v in raw.items() if k not in _SPEC_EXTRAS})
    except ValidationError:
        return None


def _facts_of(section: Any, transformer: Transformer) -> SectionFacts | None:
    """Field kinds for predicates; None while the section is undesigned."""
    spec = _spec_of(section)
    return section_facts(spec, transformer, name=section.name) if spec is not None else None


def _parse_sources(raw: dict[str, Any]) -> dict[str, Any]:
    """Declared sources that parse; a malformed one is skipped, not fatal."""
    out: dict[str, Any] = {}
    for name, value in raw.items():
        try:
            out[name] = _SOURCE.validate_python(value)
        except ValidationError:
            continue
    return out


def _parse_sort(text: str | None) -> Sort | None:
    """`field`, `field:asc` or `-field`."""
    if not text:
        return None
    if text.startswith("-"):
        return Sort(field=text[1:], dir="desc")
    field, _, direction = text.partition(":")
    return Sort(field=field, dir="asc" if direction == "asc" else "desc")


def _trend_series(
    by_day: dict[date, tuple[int, int]], *, days: int
) -> list[TrendPointOut]:
    """Every day in the window, oldest first, zeroes included.

    The gaps are filled here rather than in SQL: a chart needs a point per day
    to draw a line, and a query should return what happened, not invent rows
    for days on which nothing did.
    """
    today = datetime.now(UTC).date()
    series = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        runs, failed = by_day.get(day, (0, 0))
        series.append(TrendPointOut(day=day, runs=runs, failed=failed))
    return series


def _app_tiles(
    sections: list[SectionViewOut], trend: list[TrendPointOut]
) -> list[AppTileOut]:
    """The four figures Overview leads with.

    DERIVED, deliberately. `AppSpec` has an app-level tiles field and nothing
    authors it yet, so rather than leave the row empty (or worse, show four
    zeroes, which reads as a broken dashboard) these are the four structural
    questions every app can answer about itself:

        how much does it hold · what needs me · what did it do today ·
        what is not working

    When authored tiles arrive they replace these; the shape is already right,
    so the renderer will not change.

    A tile is omitted only when the app genuinely cannot answer it — an app
    with no live section has no "today", and an empty card is worse than three
    cards.
    """
    live = [section for section in sections if section.is_live]
    # Records counts EVERY section: a section that was switched off still holds
    # the history it built, and hiding it would make the app look emptier than
    # it is. Needs-you counts only live ones — a section that is not running
    # cannot be waiting on anybody.
    held = sum(section.total_rows for section in sections)
    needs = sum(section.attention_rows for section in live)
    today = trend[-1] if trend else None
    # PLANNED sections are proposals, not things that failed to finish — they
    # get their own quiet card rather than swelling "Not set up" in red.
    planned = [section for section in sections if str(section.design_status) == "planned"]
    dormant = [
        section for section in sections
        if not section.is_live and str(section.design_status) != "planned"
    ]

    tiles = [
        AppTileOut(
            id="held",
            label="Records",
            value=str(held),
            count=held,
            note=_held_note(sections),
        ),
        AppTileOut(
            id="needs_you",
            label="Needs you",
            value=str(needs),
            count=needs,
            tone="urgent" if needs else "positive",
            # A note, not a delta — so the renderer shows no arrow. "All good ↗"
            # implies a movement that did not happen.
            note=None if needs else "All good",
        ),
    ]
    if today is not None:
        tiles.append(
            AppTileOut(
                id="ran_today",
                label="Ran today",
                value=str(today.runs),
                count=today.runs,
                note=_ran_today_note(trend),
            )
        )
    # The fourth card answers whichever question this app actually has: things
    # that broke, or things never finished being set up. An app with neither
    # gets three cards, which is a better row than a fourth reading zero.
    failed = sum(point.failed for point in trend)
    if failed:
        tiles.append(
            AppTileOut(
                id="failed",
                label="Didn't finish",
                value=str(failed),
                count=failed,
                tone="urgent",
                note=f"in the last {len(trend)} days",
            )
        )
    elif dormant:
        # Built and waiting to be switched on — a state, not an alarm. Red
        # "Not set up" made a freshly built app read as broken.
        tiles.append(
            AppTileOut(
                id="not_set_up",
                label="Not switched on",
                value=str(len(dormant)),
                count=len(dormant),
                tone="plain",
                note=dormant[0].name if len(dormant) == 1 else None,
            )
        )
    elif planned:
        tiles.append(
            AppTileOut(
                id="planned",
                label="Planned",
                value=str(len(planned)),
                count=len(planned),
                tone="plain",
                note="Build it to make them real",
            )
        )
    return tiles


def _held_note(sections: list[SectionViewOut]) -> str | None:
    """"across 3 sections", or nothing when there is only one to be across."""
    holding = [section for section in sections if section.total_rows]
    if len(holding) < 2:
        return None
    return f"across {len(holding)} sections"


def _ran_today_note(trend: list[TrendPointOut]) -> str | None:
    """"12 more than yesterday", or nothing.

    Compared against yesterday rather than an average, because that is the
    comparison a person makes unprompted. Equal days say nothing at all: "the
    same as yesterday" is a sentence that earns no space.
    """
    if len(trend) < 2:
        return None
    today, yesterday = trend[-1].runs, trend[-2].runs
    if today == yesterday:
        return None
    delta = today - yesterday
    return f"{abs(delta)} {'more' if delta > 0 else 'fewer'} than yesterday"


def _comment_out(row: Any, user_id: str) -> CommentOut:
    """`mine` is the delete affordance, decided here rather than in the browser."""
    return CommentOut(
        id=row.id, body=row.body, at=row.created_at, by=row.created_by,
        mine=row.created_by == user_id,
    )
