"""Persistence for app composition, specs, transformers and rows."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseRepository

from .constants import (
    COMMENT_PAGE_LIMIT,
    AppStatus,
    DesignStatus,
    SectionArchetype,
    SourceKind,
    SpecSource,
)
from .models import (
    ProductApp,
    ProductAppComment,
    ProductAppRun,
    ProductAppSection,
    ProductAppSource,
    ProductAppTransformer,
    ProductAppVersion,
)


@dataclass(frozen=True)
class NewSection:
    """One section being created, and what backs it.

    `capability_ref` is set when the section is a single connector or agent
    rather than a whole workflow. Its `workflow_id` still points at a real
    one-step workflow — the ref is provenance, so the designer can derive this
    section's screen from the capability's own schema instead of asking a model,
    and so the UI can say what kind of part it is.
    """

    name: str
    workflow_id: str | None
    icon: str | None = None
    capability_ref: str | None = None
    #: Set for a section proposed in the builder and not yet built. It gets a
    #: row and a spec so the app can be SEEN, and no source row — the part
    #: that feeds it is bound when it is built (`bind_section_source`).
    planned_spec: dict[str, Any] | None = None

    @property
    def planned(self) -> bool:
        return self.planned_spec is not None

    @property
    def kind(self) -> SourceKind:
        if not self.capability_ref:
            return SourceKind.workflow
        return (
            SourceKind.agent
            if self.capability_ref.startswith("agent.")
            else SourceKind.connector
        )


@dataclass(frozen=True)
class InstalledSection:
    """One section copied out of a public app: the draft workflow created for
    it, and the spec it shows until its own publish designs it for real."""

    name: str
    icon: str | None
    workflow_id: str
    archetype: str
    spec: dict[str, Any] = field(default_factory=dict)


class WorkflowAppRepository(BaseRepository):
    """Owns the product_app tables. Never reads run internals."""

    # ── Apps ────────────────────────────────────────────────────────────────

    async def create_app(
        self,
        *,
        account_id: str,
        slug: str,
        name: str,
        description: str | None,
        icon: str | None,
        accent: str | None,
        sections: list[NewSection],
        status: AppStatus = AppStatus.active,
        spec: dict[str, Any] | None = None,
    ) -> ProductApp:
        """Create the app and its sections in one transaction, so a half-built
        app can never exist. Access comes from account membership.

        `status` is `draft` while the builder is still working on it — the row
        exists so the work is not the browser's to lose, but a draft is out of
        the gallery and cannot be switched on."""
        async with self._session_factory() as session:
            app = ProductApp(
                id=new_id("product_app"),
                account_id=account_id,
                slug=slug,
                name=name,
                description=description,
                icon=icon,
                accent=accent,
                status=status,
                spec=dict(spec or {}),
            )
            session.add(app)
            for position, new_section in enumerate(sections):
                session.add_all(self._section_rows(app.id, new_section, position))
            await session.commit()
            await session.refresh(app)
            return app

    @staticmethod
    def _section_rows(
        app_id: str, new_section: NewSection, position: int
    ) -> list[ProductAppSection | ProductAppSource]:
        """One section row, and its source row unless it is only PLANNED.

        A planned section is the app as proposed: it has a spec so the person
        can see what they are accepting, and no source, because the part that
        will feed it does not exist yet. `bind_section_source` completes it.
        """
        section = ProductAppSection(
            id=new_id("product_app_section"),
            app_id=app_id,
            name=new_section.name,
            icon=new_section.icon,
            archetype=(
                SectionArchetype.tracker
                if (new_section.planned_spec or {}).get("archetype") == "tracker"
                else SectionArchetype.utility
            ),
            position=position,
        )
        if new_section.planned:
            section.spec = dict(new_section.planned_spec or {})
            section.design_status = DesignStatus.planned
            return [section]
        return [
            section,
            ProductAppSource(
                id=new_id("product_app_source"),
                section_id=section.id,
                kind=new_section.kind,
                workflow_id=new_section.workflow_id,
                capability_ref=new_section.capability_ref,
            ),
        ]

    async def bind_section_source(
        self, *, section_id: str, workflow_id: str, capability_ref: str | None = None
    ) -> ProductAppSection | None:
        """Give a PLANNED section the part that now feeds it. The row keeps its
        id, name and position — what the person accepted is what fills in —
        and its design goes back to `pending` so the worker designs it for
        real on publish. None when the section is not planned."""
        async with self._session_factory() as session:
            section = await session.get(ProductAppSection, section_id)
            if section is None or section.design_status != DesignStatus.planned:
                return None
            probe = NewSection(
                name=section.name, workflow_id=workflow_id, capability_ref=capability_ref
            )
            session.add(
                ProductAppSource(
                    id=new_id("product_app_source"),
                    section_id=section.id,
                    kind=probe.kind,
                    workflow_id=workflow_id,
                    capability_ref=capability_ref,
                )
            )
            section.design_status = DesignStatus.pending
            await session.commit()
            await session.refresh(section)
            return section

    async def install_app(
        self,
        *,
        account_id: str,
        slug: str,
        name: str,
        description: str | None,
        icon: str | None,
        accent: str | None,
        installed_from: str,
        status: AppStatus = AppStatus.active,
        sections: list[InstalledSection],
    ) -> ProductApp:
        """Write a copied app whole: sections, sources and carried specs.

        Separate from `create_app` because nothing is queued for design here.
        The copied spec is what the user previews; the real one is made when
        they publish, so an edited workflow always gets a matching app.
        """
        async with self._session_factory() as session:
            app = ProductApp(
                id=new_id("product_app"),
                account_id=account_id,
                slug=slug,
                name=name,
                description=description,
                icon=icon,
                accent=accent,
                status=status,
                spec={},
                installed_from=installed_from,
            )
            session.add(app)
            for position, item in enumerate(sections):
                designed = bool(item.spec)
                section = ProductAppSection(
                    id=new_id("product_app_section"),
                    app_id=app.id,
                    name=item.name,
                    icon=item.icon,
                    archetype=SectionArchetype(item.archetype),
                    position=position,
                    spec=item.spec,
                    design_status=DesignStatus.ready if designed else DesignStatus.pending,
                )
                session.add(section)
                session.add(
                    ProductAppSource(
                        id=new_id("product_app_source"),
                        section_id=section.id,
                        kind=SourceKind.workflow,
                        workflow_id=item.workflow_id,
                    )
                )
            await session.commit()
            await session.refresh(app)
            return app

    # ── Gallery: public apps, deliberately read across accounts ─────────────

    async def list_public_apps(self) -> list[ProductApp]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp)
                .where(ProductApp.is_public.is_(True), ProductApp.status == AppStatus.active)
                .order_by(ProductApp.name)
            )
            return list(result.scalars().all())

    async def installed_source_ids(self, account_id: str) -> set[str]:
        """Which public apps this account already installed."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp.installed_from).where(
                    ProductApp.account_id == account_id,
                    ProductApp.installed_from.is_not(None),
                    ProductApp.status == AppStatus.active,
                )
            )
            return {row for row in result.scalars().all() if row}

    async def install_counts(self) -> dict[str, int]:
        """How many live apps were installed from each public app.

        One grouped query for the whole gallery rather than a count per card —
        the difference between one round trip and forty. Only ACTIVE installs
        count: an archived copy is not a team using it, and a draft is somebody
        halfway through deciding.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp.installed_from, func.count())
                .where(
                    ProductApp.installed_from.is_not(None),
                    ProductApp.status == AppStatus.active,
                )
                .group_by(ProductApp.installed_from)
            )
            return {row[0]: row[1] for row in result.all() if row[0]}

    async def get_public_app(self, app_id: str) -> ProductApp | None:
        """No account filter — that IS what public means. Nothing else in this
        repository reads an app the caller does not own."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp).where(
                    ProductApp.id == app_id,
                    ProductApp.is_public.is_(True),
                    ProductApp.status == AppStatus.active,
                )
            )
            return result.scalar_one_or_none()

    async def set_public(
        self, app_id: str, account_id: str, *, public: bool, category: str | None
    ) -> ProductApp | None:
        """Its own method rather than `update_app`, which drops None/False."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            app = result.scalar_one_or_none()
            if app is None:
                return None
            app.is_public = public
            app.category = category
            await session.commit()
            await session.refresh(app)
            return app

    async def latest_transformer(self, section_id: str) -> ProductAppTransformer | None:
        """The newest transform a section has — what a copy carries over. The
        copy re-pins it to its own version, so which one it came from is only a
        question of being the most recently designed."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppTransformer)
                .where(ProductAppTransformer.section_id == section_id)
                .order_by(ProductAppTransformer.created_at.desc())
                .limit(1)
            )
            return result.scalars().first()

    async def get_app(self, app_id: str, account_id: str) -> ProductApp | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            return result.scalar_one_or_none()

    async def get_app_by_slug(self, slug: str, account_id: str) -> ProductApp | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp).where(
                    ProductApp.slug == slug, ProductApp.account_id == account_id
                )
            )
            return result.scalar_one_or_none()

    async def list_apps(self, account_id: str) -> list[ProductApp]:
        """Your apps, drafts included.

        A draft is unfinished business, not a secret: leaving it out of this
        list is what made an interrupted build impossible to find again. The
        PUBLIC queries — the gallery, and what counts as "installed" — stay
        `active` only, so nobody else ever meets one.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp)
                .where(
                    ProductApp.account_id == account_id,
                    ProductApp.status.in_((AppStatus.active, AppStatus.draft)),
                )
                .order_by(ProductApp.created_at.desc())
            )
            return list(result.scalars().all())

    async def slug_exists(self, slug: str, account_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp.id).where(
                    ProductApp.slug == slug, ProductApp.account_id == account_id
                )
            )
            return result.scalar_one_or_none() is not None

    async def update_app(
        self, app_id: str, account_id: str, **values: object
    ) -> ProductApp | None:
        changes = {key: value for key, value in values.items() if value is not None}
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            app = result.scalar_one_or_none()
            if app is None:
                return None
            for key, value in changes.items():
                setattr(app, key, value)
            await session.commit()
            await session.refresh(app)
            return app

    async def archive_app(self, app_id: str, account_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductApp).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            app = result.scalar_one_or_none()
            if app is None:
                return False
            app.status = AppStatus.archived
            await session.commit()
            return True

    # ── Sections ────────────────────────────────────────────────────────────

    async def list_sections(self, app_id: str) -> list[tuple[ProductAppSection, str | None]]:
        """Sections in display order, each with its backing workflow id."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSection, ProductAppSource.workflow_id)
                .outerjoin(
                    ProductAppSource,
                    ProductAppSource.section_id == ProductAppSection.id,
                )
                .where(ProductAppSection.app_id == app_id)
                .order_by(ProductAppSection.position, ProductAppSection.created_at)
            )
            return [(row[0], row[1]) for row in result.all()]

    async def section_kinds(self, app_id: str) -> dict[str, str]:
        """`{section_id: workflow | connector | agent}`.

        Separate from `list_sections` on purpose: ten callers unpack that
        method's 2-tuple, and widening it to carry one column nobody else wants
        would edit all ten. One extra query on the one screen that needs it is
        the cheaper trade.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSource.section_id, ProductAppSource.kind)
                .join(ProductAppSection, ProductAppSection.id == ProductAppSource.section_id)
                .where(ProductAppSection.app_id == app_id)
            )
            return {row[0]: str(row[1]) for row in result.all()}

    async def get_section(self, section_id: str, app_id: str) -> ProductAppSection | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSection).where(
                    ProductAppSection.id == section_id,
                    ProductAppSection.app_id == app_id,
                )
            )
            return result.scalar_one_or_none()

    async def sections_using_workflow(
        self, workflow_id: str, account_id: str
    ) -> list[tuple[str, str, str]]:
        """`(section_id, section_name, app_name)` for every LIVE section this
        workflow feeds.

        Archived apps are excluded: their sections are already out of service, so
        letting them veto an archive would strand the workflow instead.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(
                    ProductAppSection.id,
                    ProductAppSection.name,
                    ProductApp.name,
                )
                .join(ProductAppSource, ProductAppSource.section_id == ProductAppSection.id)
                .join(ProductApp, ProductApp.id == ProductAppSection.app_id)
                .where(
                    ProductAppSource.workflow_id == workflow_id,
                    ProductApp.account_id == account_id,
                    ProductApp.status != AppStatus.archived,
                )
                .order_by(ProductApp.name, ProductAppSection.position)
            )
            return [(row[0], row[1], row[2]) for row in result.all()]

    async def section_workflow_id(self, section_id: str) -> str | None:
        """The section's first feed. Single-source today; `section_workflow_ids`
        is what the read path uses so multi-source needs no new call site."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSource.workflow_id)
                .where(ProductAppSource.section_id == section_id)
                .order_by(ProductAppSource.created_at)
            )
            return result.scalars().first()

    async def section_workflow_ids(self, section_id: str) -> list[str]:
        """Every workflow feeding this section — what the run page selects over.
        A list from the start so multi-source is a data change, not a code one."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSource.workflow_id)
                .where(
                    ProductAppSource.section_id == section_id,
                    ProductAppSource.workflow_id.is_not(None),
                )
                .order_by(ProductAppSource.created_at)
            )
            return [row for row in result.scalars().all() if row]

    async def add_section(self, *, app_id: str, new_section: NewSection) -> ProductAppSection:
        """Append one section, backed exactly the way `create_app` backs its own.

        Takes a `NewSection` rather than loose fields so `kind` is derived in ONE
        place. It used to take them loose and hardcode `kind=workflow` with no
        `capability_ref`, which meant the same connector added to an existing app
        lost the provenance it keeps when added at create time — and with it the
        schema its screen is derived from, falling back to a model call.
        """
        async with self._session_factory() as session:
            next_position = await session.scalar(
                select(func.coalesce(func.max(ProductAppSection.position), -1) + 1).where(
                    ProductAppSection.app_id == app_id
                )
            )
            rows = self._section_rows(app_id, new_section, int(next_position or 0))
            section = rows[0]
            session.add_all(rows)
            await session.commit()
            await session.refresh(section)
            return section

    async def update_section(
        self, section_id: str, app_id: str, **values: object
    ) -> ProductAppSection | None:
        changes = {key: value for key, value in values.items() if value is not None}
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSection).where(
                    ProductAppSection.id == section_id,
                    ProductAppSection.app_id == app_id,
                )
            )
            section = result.scalar_one_or_none()
            if section is None:
                return None
            for key, value in changes.items():
                setattr(section, key, value)
            await session.commit()
            await session.refresh(section)
            return section

    async def reorder_section(self, section_id: str, app_id: str, to: int) -> bool:
        """Move one section to `to` and renumber the rest 0..n-1.

        Setting `position` alone is not a reorder and never was: it left the
        section it displaced sitting on the same number, and two sections at
        position 0 fall back to the `created_at` tiebreak — so the move either
        did nothing or landed somewhere nobody asked for. Renumbering the whole
        list is the only way the stored order matches the shown one.

        Clamped rather than refused: a stale page asking for position 7 of 3
        means "last", which is what the person seeing that page intended.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSection)
                .where(ProductAppSection.app_id == app_id)
                .order_by(ProductAppSection.position, ProductAppSection.created_at)
            )
            sections = list(result.scalars().all())
            moving = next((s for s in sections if s.id == section_id), None)
            if moving is None:
                return False
            sections.remove(moving)
            sections.insert(max(0, min(to, len(sections))), moving)
            for index, section in enumerate(sections):
                section.position = index
            await session.commit()
            return True

    async def remove_section(self, section_id: str, app_id: str) -> bool:
        async with self._session_factory() as session:
            existing = await session.execute(
                select(ProductAppSection.id).where(
                    ProductAppSection.id == section_id,
                    ProductAppSection.app_id == app_id,
                )
            )
            if existing.scalar_one_or_none() is None:
                return False
            await session.execute(
                delete(ProductAppSection).where(ProductAppSection.id == section_id)
            )
            await session.commit()
            return True

    # ── Section design (written by the design worker) ───────────────────────

    # ── Versions ────────────────────────────────────────────────────────────

    async def delete_app(self, app_id: str, account_id: str) -> bool:
        """Erase an app and everything under it.

        Only ever called for a DRAFT — one that was never activated, so nothing
        outside it can refer to it. Sections, sources, transformers and versions
        all cascade on the foreign key, which is why this is a single delete
        rather than a walk.
        """
        async with self._session_factory() as session:
            app = await session.scalar(
                select(ProductApp).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            if app is None:
                return False
            await session.delete(app)
            await session.commit()
            return True

    async def set_pinned(
        self, app_id: str, account_id: str, pinned: bool
    ) -> ProductApp | None:
        async with self._session_factory() as session:
            app = await session.scalar(
                select(ProductApp).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            if app is None:
                return None
            app.pinned = pinned
            await session.commit()
            await session.refresh(app)
            return app

    async def set_status(
        self, app_id: str, account_id: str, status: AppStatus
    ) -> ProductApp | None:
        async with self._session_factory() as session:
            app = await session.scalar(
                select(ProductApp).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            if app is None:
                return None
            app.status = status
            await session.commit()
            await session.refresh(app)
            return app

    async def bump_version(self, app_id: str, reason: str) -> int | None:
        """Record what the app is made of right now, as version N+1.

        Called from the EFFECT, never from the button: adding a part, removing
        one, and a section being re-designed all land here, and so will editing
        a workflow's steps from inside the app when that exists — because that
        edit ends in a re-design too. Hooking on the cause would have needed a
        second implementation the day the UI grew another way in.

        Returns the new version, or None when the app is gone.
        """
        async with self._session_factory() as session:
            app = await session.get(ProductApp, app_id)
            if app is None:
                return None

            rows = await session.execute(
                select(ProductAppSection)
                .where(ProductAppSection.app_id == app_id)
                .order_by(ProductAppSection.position)
            )
            sections = list(rows.scalars().all())

            manifest = []
            for section in sections:
                transformer = await session.scalar(
                    select(ProductAppTransformer).where(
                        ProductAppTransformer.section_id == section.id
                    )
                )
                source = await session.scalar(
                    select(ProductAppSource).where(
                        ProductAppSource.section_id == section.id
                    )
                )
                manifest.append(
                    {
                        "section_id": section.id,
                        "name": section.name,
                        "position": section.position,
                        "archetype": str(section.archetype),
                        # Embedded, not referenced: a section's spec is
                        # overwritten in place and its transformer row is
                        # upserted, so an id would name a row whose contents
                        # had since changed.
                        "spec": section.spec or {},
                        "transform": (transformer.transform if transformer else {}) or {},
                        # A safe pointer — workflow versions are append-only.
                        "workflow_id": source.workflow_id if source else None,
                        "workflow_version_id": source.workflow_version_id if source else None,
                    }
                )

            version = (app.version or 1) + 1
            app.version = version
            session.add(
                ProductAppVersion(
                    id=new_id("product_app_version"),
                    app_id=app_id,
                    version=version,
                    reason=reason,
                    manifest={
                        "name": app.name,
                        "description": app.description,
                        "icon": app.icon,
                        "accent": app.accent,
                        "sections": manifest,
                    },
                )
            )
            await session.commit()
            return version

    async def list_versions(self, app_id: str, account_id: str) -> list[ProductAppVersion]:
        async with self._session_factory() as session:
            owned = await session.scalar(
                select(ProductApp.id).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            if owned is None:
                return []
            result = await session.execute(
                select(ProductAppVersion)
                .where(ProductAppVersion.app_id == app_id)
                .order_by(ProductAppVersion.version.desc())
            )
            return list(result.scalars().all())

    async def get_version(
        self, app_id: str, account_id: str, version: int
    ) -> ProductAppVersion | None:
        async with self._session_factory() as session:
            owned = await session.scalar(
                select(ProductApp.id).where(
                    ProductApp.id == app_id, ProductApp.account_id == account_id
                )
            )
            if owned is None:
                return None
            row = await session.scalar(
                select(ProductAppVersion).where(
                    ProductAppVersion.app_id == app_id,
                    ProductAppVersion.version == version,
                )
            )
            return row if isinstance(row, ProductAppVersion) else None

    async def restore_version(
        self, app_id: str, account_id: str, version: int
    ) -> list[str]:
        """Put back what a version says each part looked like.

        PRESENTATION ONLY — names, specs, lenses. It does not rewind a
        workflow to the version this one was designed against: that workflow is
        a live automation which may back other things, and quietly changing what
        it does because someone rolled back a screen would be a far bigger act
        than the one they asked for. Returns the parts whose workflow has moved
        on since, so the caller can say so.
        """
        stored = await self.get_version(app_id, account_id, version)
        if stored is None:
            return []

        moved: list[str] = []
        async with self._session_factory() as session:
            sections_in_version = (stored.manifest or {}).get("sections")
            for entry in sections_in_version if isinstance(sections_in_version, list) else []:
                section = await session.get(ProductAppSection, entry["section_id"])
                if section is None:
                    continue
                section.name = entry["name"]
                section.position = entry["position"]
                section.spec = entry.get("spec") or {}
                transformer = await session.scalar(
                    select(ProductAppTransformer).where(
                        ProductAppTransformer.section_id == section.id
                    )
                )
                if transformer is not None:
                    transformer.transform = entry.get("transform") or {}
                source = await session.scalar(
                    select(ProductAppSource).where(
                        ProductAppSource.section_id == section.id
                    )
                )
                pinned = entry.get("workflow_version_id")
                if source is not None and pinned and source.workflow_version_id != pinned:
                    moved.append(entry["name"])
            await session.commit()
        return moved

    async def store_section_design(
        self,
        *,
        section_id: str,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str,
        archetype: str,
        spec: dict[str, Any],
        transform: dict[str, Any],
        source: str,
        content_sha256: str | None = None,
        needs_review: bool = False,
    ) -> None:
        """Persist a designed section: its spec, its ONE lens, and the feed's pin.

        One transaction: a section marked ready without its transformer would
        render columns that nothing ever fills. The lens is upserted rather than
        appended — a section has exactly one, and every run is read through it.
        """
        async with self._session_factory() as session:
            section = await session.get(ProductAppSection, section_id)
            if section is None:
                return
            section.spec = spec
            section.archetype = SectionArchetype(archetype)
            section.design_status = DesignStatus.ready
            section.design_error = None
            # Only ever set here: a rebuild that followed a real change.
            if needs_review:
                section.needs_review = True

            existing = await session.execute(
                select(ProductAppTransformer).where(
                    ProductAppTransformer.section_id == section_id
                )
            )
            row = existing.scalar_one_or_none()
            if row is None:
                session.add(
                    ProductAppTransformer(
                        id=new_id("product_app_transformer"),
                        section_id=section_id,
                        transform=transform,
                        source=SpecSource(source),
                    )
                )
            else:
                row.transform = transform
                row.source = SpecSource(source)

            await self._pin_source(
                session,
                section_id=section_id,
                workflow_id=workflow_id,
                workflow_version_id=workflow_version_id,
                content_sha256=content_sha256,
            )
            app_id = section.app_id
            await session.commit()

        # After the commit, so the manifest records what was actually stored.
        # A re-design is the one change nobody asked for — it follows a workflow
        # publish — which is exactly why it deserves a version to go back to.
        await self.bump_version(app_id, "section_redesigned")

    async def source_fingerprint(self, section_id: str, workflow_id: str) -> str | None:
        """The document hash this feed was last designed against.

        Lives on the source because it describes the FEED, not the lens: a
        republish whose hash matches just moves the pin instead of paying for a
        model call to rewrite the same spec.
        """
        async with self._session_factory() as session:
            return await session.scalar(
                select(ProductAppSource.content_sha256).where(
                    ProductAppSource.section_id == section_id,
                    ProductAppSource.workflow_id == workflow_id,
                )
            )

    async def repin_source(
        self,
        *,
        section_id: str,
        workflow_id: str,
        workflow_version_id: str,
        content_sha256: str | None,
    ) -> None:
        """A republish that changed nothing: move the feed's pin, keep the lens.

        Was `repin_transformer`, which copied the whole transform onto a new
        version row. With one lens per section there is nothing to copy — only
        the source's record of which version it is designed against moves.
        """
        async with self._session_factory() as session:
            await self._pin_source(
                session,
                section_id=section_id,
                workflow_id=workflow_id,
                workflow_version_id=workflow_version_id,
                content_sha256=content_sha256,
            )
            await session.commit()

    async def _pin_source(
        self,
        session: Any,
        *,
        section_id: str,
        workflow_id: str,
        workflow_version_id: str,
        content_sha256: str | None,
    ) -> None:
        """Record which version of a feed this section is designed against."""
        result = await session.execute(
            select(ProductAppSource).where(
                ProductAppSource.section_id == section_id,
                ProductAppSource.workflow_id == workflow_id,
            )
        )
        feed = result.scalar_one_or_none()
        if feed is None:
            return
        feed.workflow_version_id = workflow_version_id
        feed.content_sha256 = content_sha256

    async def section_spec(self, section_id: str) -> dict[str, Any] | None:
        """The section's current stored spec — offered to the author agent as
        prior art on a redesign, so a republish doesn't relabel things a person
        is already used to for no reason."""
        async with self._session_factory() as session:
            section = await session.get(ProductAppSection, section_id)
            if section is None or not section.spec:
                return None
            return section.spec

    async def flag_needs_review(self, section_id: str) -> None:
        """A redesign attempt could not beat validation, so the prior transform
        was kept as-is (see `repin_transformer`) rather than breaking a section
        that was working. No fresh spec was written here — only the flag."""
        async with self._session_factory() as session:
            section = await session.get(ProductAppSection, section_id)
            if section is None:
                return
            section.needs_review = True
            await session.commit()

    async def clear_review(self, section_id: str, app_id: str) -> bool:
        """Someone looked. The banner goes away until the next real change."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSection).where(
                    ProductAppSection.id == section_id,
                    ProductAppSection.app_id == app_id,
                )
            )
            section = result.scalar_one_or_none()
            if section is None:
                return False
            section.needs_review = False
            await session.commit()
            return True

    async def mark_section_failed(self, section_id: str, reason: str) -> None:
        """Record why a section could not be designed. The user sees the reason
        and retries; nothing generic is stored in its place."""
        async with self._session_factory() as session:
            section = await session.get(ProductAppSection, section_id)
            if section is None:
                return
            section.design_status = DesignStatus.failed
            section.design_error = reason[:2000]
            await session.commit()

    async def mark_section_unpublished(self, section_id: str) -> None:
        """The section's workflow is not live yet — not an error, so it does not
        share `failed`'s status or its reason text. Sharing them made a section
        nobody had switched on yet read identically to one that was genuinely
        broken."""
        async with self._session_factory() as session:
            section = await session.get(ProductAppSection, section_id)
            if section is None:
                return
            section.design_status = DesignStatus.unpublished
            section.design_error = None
            await session.commit()

    # ── Run facts (read path) ───────────────────────────────────────────────

    async def run_counts_by_day(
        self,
        workflow_ids: list[str],
        *,
        days: int,
    ) -> dict[date, tuple[int, int]]:
        """`{day: (runs, failed)}` for the last `days` days, one GROUP BY.

        The app's trend has to come from a rollup rather than the rows: a chart
        over 90 days of a busy app would otherwise transform every run in that
        window to count it. Days with no runs are absent — the caller fills the
        gaps, because a chart needs the zeroes and a query should not invent
        rows that do not exist.
        """
        if not workflow_ids or days <= 0:
            return {}
        since = datetime.now(UTC) - timedelta(days=days - 1)
        day = func.date_trunc("day", ProductAppRun.started_at)
        async with self._session_factory() as session:
            result = await session.execute(
                select(
                    day.label("day"),
                    func.count().label("runs"),
                    func.count().filter(ProductAppRun.status == "failed").label("failed"),
                )
                .where(
                    ProductAppRun.workflow_id.in_(workflow_ids),
                    ProductAppRun.started_at >= since,
                )
                .group_by(day)
            )
            return {row.day.date(): (row.runs, row.failed) for row in result.all()}

    async def app_runs(
        self,
        workflow_ids: list[str],
        *,
        limit: int,
    ) -> list[tuple[ProductAppRun, str]]:
        """The app's most recent runs across ALL its sections, newest first.

        Reads `product_app_run` rather than the runs service, deliberately: this
        table is the app's OWN copy, kept forever with no foreign key, so a feed
        built on it still says what happened last quarter after run retention
        has trimmed the engine's tables (50 runs per workflow, step detail at
        20). It also already carries `step_status`, so the per-step detail needs
        no second source.

        Each row comes back with its workflow id so the caller can name the
        section it belongs to — the reader thinks in sections, never workflows.
        """
        if not workflow_ids:
            return []
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppRun)
                .where(ProductAppRun.workflow_id.in_(workflow_ids))
                .order_by(ProductAppRun.started_at.desc(), ProductAppRun.run_id.desc())
                .limit(limit)
            )
            return [(run, run.workflow_id) for run in result.scalars().all()]

    async def section_runs(
        self,
        workflow_ids: list[str],
        *,
        limit: int,
        before: tuple[datetime, str] | None = None,
    ) -> tuple[list[ProductAppRun], int, int]:
        """A page of this section's runs, plus the counts the tiles need.

        Newest first — a run IS a row, so the page boundary users understand
        (run count) is the pagination. KEYSET (`before` = the last row seen, as
        (started_at, run_id)), not offset: runs arrive constantly, and offset
        pages duplicate rows as new arrivals shift every boundary under the
        reader. Counts are SQL aggregates over indexed columns, never a scan:
        a section with 40,000 runs costs what one with 40 costs.
        """
        if not workflow_ids:
            return [], 0, 0
        async with self._session_factory() as session:
            query = (
                select(ProductAppRun)
                .where(ProductAppRun.workflow_id.in_(workflow_ids))
                .order_by(ProductAppRun.started_at.desc(), ProductAppRun.run_id.desc())
                .limit(limit)
            )
            if before is not None:
                at, run_id = before
                query = query.where(
                    (ProductAppRun.started_at < at)
                    | (
                        (ProductAppRun.started_at == at)
                        & (ProductAppRun.run_id < run_id)
                    )
                )
            rows = await session.execute(query)
            total = await session.scalar(
                select(func.count())
                .select_from(ProductAppRun)
                .where(ProductAppRun.workflow_id.in_(workflow_ids))
            )
            # "Needs attention" is a status question, so it stays SQL. Rows whose
            # attention comes from a FAILED STEP inside an otherwise-fine run are
            # resolved by the lens at read time, over the fetched page only.
            attention = await session.scalar(
                select(func.count())
                .select_from(ProductAppRun)
                .where(
                    ProductAppRun.workflow_id.in_(workflow_ids),
                    ProductAppRun.status == "failed",
                )
            )
            return list(rows.scalars().all()), int(total or 0), int(attention or 0)

    async def section_run(
        self, run_id: str, *, workflow_ids: list[str], account_id: str
    ) -> ProductAppRun | None:
        """One run, ONLY if it belongs to this section's feeds and account —
        the row-expand lookup. Scoped here rather than by run id alone so a
        run id from another app or account is simply not found."""
        if not workflow_ids:
            return None
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppRun).where(
                    ProductAppRun.run_id == run_id,
                    ProductAppRun.workflow_id.in_(workflow_ids),
                    ProductAppRun.account_id == account_id,
                )
            )
            return result.scalar_one_or_none()

    async def stage_counts(self, workflow_ids: list[str]) -> dict[str, int]:
        """runs GROUPED BY the furthest step they reached — the raw material for
        stage tiles ("3 at interview"). Step ids are mapped through the
        section's stage rules in code; this stays a GROUP BY over an indexed
        column rather than a scan over JSONB."""
        if not workflow_ids:
            return {}
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppRun.last_completed_step_id, func.count())
                .where(ProductAppRun.workflow_id.in_(workflow_ids))
                .group_by(ProductAppRun.last_completed_step_id)
            )
            return {str(step): int(count) for step, count in result.all() if step}

    async def transformer_for(self, section_id: str) -> ProductAppTransformer | None:
        """The section's ONE lens. Every run, whatever era produced it, is read
        through this — see `RUN_PROJECTION.md` for why history is re-read rather
        than pinned per version."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppTransformer).where(
                    ProductAppTransformer.section_id == section_id
                )
            )
            return result.scalar_one_or_none()

    async def sections_for_workflow(self, workflow_id: str) -> list[tuple[str, str, str]]:
        """(section_id, account_id, name) for every section backed by this
        workflow — the reverse join both write paths need: a finished run, and a
        publish that means the section must be designed again."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppSection.id, ProductApp.account_id, ProductAppSection.name)
                .join(ProductAppSource, ProductAppSource.section_id == ProductAppSection.id)
                .join(ProductApp, ProductApp.id == ProductAppSection.app_id)
                .where(ProductAppSource.workflow_id == workflow_id)
            )
            return [(row[0], row[1], row[2]) for row in result.all()]

    # ── Run facts (write path — the dual-write) ─────────────────────────────

    async def start_run(
        self,
        *,
        run_id: str,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str,
        inputs: dict[str, Any],
        started_at: datetime,
        status: str = "running",
    ) -> None:
        """The app's copy of a run, created the moment the run is.

        This is what makes an in-flight run VISIBLE — the old model wrote
        nothing until finalize, so a months-long hire-to-retire run showed an
        empty screen until it ended. Idempotent: a replayed start frame finds
        the row and leaves it alone rather than resetting a run in progress.
        """
        async with self._session_factory() as session:
            existing = await session.scalar(
                select(ProductAppRun.id).where(ProductAppRun.run_id == run_id)
            )
            if existing is not None:
                return
            session.add(
                ProductAppRun(
                    id=new_id("product_app_run"),
                    account_id=account_id,
                    workflow_id=workflow_id,
                    workflow_version_id=workflow_version_id,
                    run_id=run_id,
                    status=status,
                    inputs=inputs,
                    outputs={},
                    step_status={},
                    started_at=started_at,
                )
            )
            await session.commit()

    async def record_step(
        self,
        *,
        run_id: str,
        step_id: str,
        status: str,
        at: datetime,
    ) -> None:
        """Merge one step's outcome into the run row (live plane).

        `step_status` grows a key rather than being rewritten, so a run that
        resumes after an approval keeps everything its earlier steps recorded.
        A retried frame writes the same key with the same value, which is what
        makes this idempotent without a dedupe table.
        """
        async with self._session_factory() as session:
            row = await session.scalar(
                select(ProductAppRun).where(ProductAppRun.run_id == run_id).with_for_update()
            )
            if row is None:
                # The run started before this account had an app on it. Not an
                # error: the app simply has no copy to grow.
                return
            merged = dict(row.step_status)
            merged[step_id] = {"status": status, "at": at.isoformat()}
            row.step_status = merged
            if status == "completed":
                row.last_completed_step_id = step_id
            await session.commit()

    async def finish_run(
        self,
        *,
        run_id: str,
        status: str,
        outputs: dict[str, Any],
        finished_at: datetime | None,
    ) -> None:
        """Merge the finish report (the plane that carries step OUTPUTS).

        Outputs arrive in one batch at the end — the live frames carry status
        and timing only — so this is where a row's value-bound fields fill in.
        """
        async with self._session_factory() as session:
            row = await session.scalar(
                select(ProductAppRun).where(ProductAppRun.run_id == run_id).with_for_update()
            )
            if row is None:
                return
            if outputs:
                merged = dict(row.outputs)
                merged.update(outputs)
                row.outputs = merged
            row.status = status
            row.finished_at = finished_at
            await session.commit()

    async def set_run_status(self, *, run_id: str, status: str) -> None:
        """Status alone — a run pausing at an approval, or resuming from one."""
        async with self._session_factory() as session:
            row = await session.scalar(
                select(ProductAppRun).where(ProductAppRun.run_id == run_id)
            )
            if row is None:
                return
            row.status = status
            await session.commit()

    async def workflow_ids_with_sections(self, workflow_id: str) -> bool:
        """Whether any section is fed by this workflow — the dual-write gate.

        Written ONCE per run, never per section: several sections may share a
        workflow, and they all read the same facts through their own lens.
        """
        async with self._session_factory() as session:
            found = await session.scalar(
                select(ProductAppSource.id)
                .where(ProductAppSource.workflow_id == workflow_id)
                .limit(1)
            )
            return found is not None

    # ── Comments: ours, keyed by (section, opaque record key) ───────────────

    async def list_comments(self, section_id: str, record_key: str) -> list[ProductAppComment]:
        """One record's thread, oldest first — a conversation reads downwards."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ProductAppComment)
                .where(
                    ProductAppComment.section_id == section_id,
                    ProductAppComment.record_key == record_key,
                )
                .order_by(ProductAppComment.created_at, ProductAppComment.id)
                .limit(COMMENT_PAGE_LIMIT)
            )
            return list(result.scalars().all())

    async def add_comment(
        self, *, section_id: str, record_key: str, body: str, user_id: str
    ) -> ProductAppComment:
        async with self._session_factory() as session:
            comment = ProductAppComment(
                id=new_id("product_app_comment"),
                section_id=section_id,
                record_key=record_key,
                body=body,
                created_by=user_id,
            )
            session.add(comment)
            await session.commit()
            await session.refresh(comment)
            return comment

    async def get_comment(self, comment_id: str) -> ProductAppComment | None:
        async with self._session_factory() as session:
            return await session.get(ProductAppComment, comment_id)

    async def delete_comment(self, comment_id: str, *, user_id: str) -> bool:
        """Deletes only the caller's own — authorship is the WHERE clause, so a
        race cannot delete someone else's between the check and the delete."""
        async with self._session_factory() as session:
            result = await session.execute(
                delete(ProductAppComment).where(
                    ProductAppComment.id == comment_id,
                    ProductAppComment.created_by == user_id,
                )
            )
            await session.commit()
            return bool(result.rowcount)
