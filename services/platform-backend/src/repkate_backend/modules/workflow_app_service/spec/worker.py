"""Designs one section per message, off the create path.

Why a queue rather than designing inline: an app with several sections would
otherwise make the user wait on several model calls, and one slow call would
fail the whole create. Here the app exists immediately, each section is an
independent unit of work, and a failure is recorded on that section alone —
the rest of the app is usable.

`BaseWorker` already gives claim → handle → ack with retry and dead-lettering,
so a transient model error is retried before the section is marked failed.
"""

from __future__ import annotations

import re
from typing import Any

from repkate_backend.core.base import BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.shared.messaging.ports import QueuePort

from ..constants import DESIGN_GROUP, DESIGN_STREAM, SpecSource
from ..repository import WorkflowAppRepository
from ..store.derive import derive_store
from ..store.ports import StoreCatalogPort
from .contracts import (
    StageRule,
    TrackerSection,
    Transformer,
    TransformOut,
    TransformStore,
    UtilitySection,
)
from .grammar.blocks import Interface
from .grammar.facts import FactColumn, FactPart, SectionFacts
from .planned import deviates_from_plan
from .ports import WorkflowFactsPort, WorkflowSourcePort
from .remap import field_map, remap_fields
from .service import DesignedSection, SectionDesignError, SectionDesignService
from .validate import InterfaceReview, section_facts, validate_interface

log = get_logger(__name__)

#: The composed screen the plan carries; designed columns are re-bound under it.
INTERFACE_KEYS = ("sources", "layout", "detail")


def _without_interface(spec: dict[str, Any] | None) -> dict[str, Any] | None:
    """The designer shapes columns and bindings, never the composed screen."""
    if not spec or not spec.get("layout"):
        return spec
    return {k: v for k, v in spec.items() if k not in INTERFACE_KEYS}


def _stage_name(label: str) -> str:
    """A stage's machine name from its words: "In progress" -> "in_progress"."""
    return re.sub(r"[^a-z0-9]+", "_", str(label).strip().lower()).strip("_") or "stage"


def _from_plan(stored: dict[str, Any], store: TransformStore | None) -> DesignedSection:
    """A storage section's screen IS the plan: the store holds the agreed
    columns, so nothing is left for a model to decide. `store` is None while the
    location cannot be pinned yet (a worksheet the run creates) — the columns
    are still the agreed ones; only reading rows waits."""
    model = UtilitySection if stored.get("archetype") == "utility" else TrackerSection
    # The plan carries builder-only keys (`planned`, `view`) the render grammar
    # forbids; keep only what the section model itself declares.
    spec = {k: v for k, v in (stored or {}).items() if k in model.model_fields}
    section = model.model_validate(spec)
    # The stages the plan named are the ones people move rows through in the
    # store, so they ride the lens as person-set rules — the facts a screen is
    # validated against are read from there.
    planned = stored.get("planned") if isinstance(stored.get("planned"), dict) else {}
    stages = [
        StageRule(step="", stage=_stage_name(label), label=str(label).strip(), set_by="person")
        for label in (planned.get("stages") or [])
        if str(label).strip()
    ]
    return DesignedSection(
        section=section,
        transformer=Transformer(
            out=TransformOut(subject="{{$.trigger.id}}", stages=stages), store=store
        ),
        source=SpecSource.planned,
    )


def replan_interface(
    stored: dict[str, Any], section: Any, transformer: Any, *, name: str, facts: dict[str, Any]
) -> InterfaceReview | None:
    """Re-validate the planned `sources/layout/detail` against the designed
    section's facts. The plan's `set_by` decisions stand; blocks the store
    cannot feed are dropped with a note. None when the plan carried no screen."""
    if not stored.get("layout"):
        return None
    planned = stored.get("planned") if isinstance(stored.get("planned"), dict) else {}
    inputs = [str(i["name"]) for i in facts.get("all_inputs") or [] if i.get("name")]
    parts = [FactPart(name=n, inputs=inputs if n == name else []) for n in planned.get("parts") or [name]]
    sf = section_facts(section, transformer, name=name, parts=parts)
    plan_columns = ((stored.get("collection") or {}).get("columns")) or []
    # The plan's column NAMES are not the designed ones; labels are what survives.
    renamed = field_map(plan_columns, sf.columns)
    agreed = {
        renamed.get(c["name"], c["name"]): c
        for c in plan_columns if isinstance(c, dict) and c.get("name")
    }

    def _column(c: FactColumn) -> dict[str, Any]:
        plan = agreed.get(c.name) or {}
        return {
            **c.model_dump(),
            "set_by": "person" if plan.get("set_by") == "person" else c.set_by,
            # The plan tagged what the column IS; a design pass that left it
            # untagged must not cost the screen its chart or its date filter.
            "kind": plan.get("kind") or "field" if c.kind == "field" else c.kind,
        }

    sf = SectionFacts.model_validate({
        **sf.model_dump(),
        "columns": [_column(c) for c in sf.columns],
        "stages_set_by": planned.get("stages_set_by") or sf.stages_set_by,
        # The plan named the store; a transformer that could not pin its
        # location yet does not make the section storeless.
        "has_store": sf.has_store or bool(planned.get("keeps")),
        # Links are the PLAN's, not the design pass's: it never sees the other
        # sections, so it cannot re-decide what belongs to what.
        "sections": [p for p in planned.get("parts") or [] if p != name],
        "relations": stored.get("relations") or [],
        "related": (stored.get("detail") or {}).get("related") or [],
    })
    interface = Interface.model_validate({k: stored[k] for k in INTERFACE_KEYS if stored.get(k) is not None})
    interface = remap_fields(interface, plan_columns, sf.columns)
    return validate_interface(interface, sf)


class WorkflowPublishedAdapter:
    """Satisfies orchestration's `WorkflowPublishedPort`. Enqueue only.

    A workflow going live is the moment its sections can be designed — on the
    first publish (the app was installed as drafts) and on every republish (the
    spec must follow what the workflow now does). The version is in the
    idempotency key so a republish is never mistaken for a retry.
    """

    def __init__(self, queue: QueuePort, repository: WorkflowAppRepository) -> None:
        self._queue = queue
        self._repo = repository

    async def workflow_published(
        self, *, account_id: str, workflow_id: str, workflow_version_id: str
    ) -> None:
        for section_id, section_account, name in await self._repo.sections_for_workflow(
            workflow_id
        ):
            await self._queue.publish(
                DESIGN_STREAM,
                {
                    "section_id": section_id,
                    "section_name": name,
                    "account_id": section_account or account_id,
                    "workflow_id": workflow_id,
                },
                f"design:{section_id}:{workflow_version_id}",
            )


class SectionDesignWorker(BaseWorker):
    stream = DESIGN_STREAM
    group = DESIGN_GROUP
    lease_sec = 300
    system_actor_name = "app-designer"

    def __init__(
        self,
        queue: QueuePort,
        *,
        repository: WorkflowAppRepository,
        design: SectionDesignService,
        facts: WorkflowFactsPort | None,
        workflows: WorkflowSourcePort | None,
        catalog: StoreCatalogPort | None = None,
    ) -> None:
        super().__init__(queue)
        self._repo = repository
        self._design = design
        self._facts = facts
        self._workflows = workflows
        self._catalog = catalog

    async def handle(self, message: dict[str, Any]) -> None:
        section_id = str(message.get("section_id") or "")
        account_id = str(message.get("account_id") or "")
        workflow_id = str(message.get("workflow_id") or "")
        section_name = str(message.get("section_name") or "")
        if not (section_id and account_id and workflow_id):
            log.error("section_design_message_incomplete", message=message)
            return

        if self._facts is None or self._workflows is None:  # pragma: no cover — wiring
            await self._repo.mark_section_failed(section_id, "App design is unavailable.")
            return

        try:
            # A message from attach names the DRAFT version, so the section is
            # designed before publish; a publish message names none and reads
            # what is live. A version that no longer resolves falls back too.
            version_id = str(message.get("workflow_version_id") or "")
            live = (
                await self._workflows.get_version(workflow_id, version_id, account_id)
                if version_id
                else None
            )
            if live is None:
                live = await self._workflows.get_live(workflow_id, account_id)
            if live is None:
                # Not a failure — there is simply nothing live to design against
                # yet. Sharing `failed` here made "hasn't been published" and
                # "design genuinely broke" look identical on the app view.
                await self._repo.mark_section_unpublished(section_id)
                return
            fingerprint = str(getattr(live, "content_sha256", "") or "")
            previous = await self._repo.latest_transformer(section_id)
            if fingerprint and await self._reused(section_id, workflow_id, live, fingerprint):
                return
            # A rebuild that REPLACES an existing design followed a real change,
            # so the screen may no longer say what was agreed to.
            changed = previous is not None
            facts = await self._facts.facts_for(live.workflow_json)
            template_spec = await self._workflows.template_app_spec(workflow_id, account_id)
            # The stored spec is the PLAN until the first design lands (only
            # `store_section_design` writes a spec with a transformer), then the
            # previous authored design. Either steers the model; a template
            # redesign already has its own frozen spec to copy.
            stored = (
                await self._repo.section_spec(section_id)
                if template_spec is None and (previous is None or previous.source == "authored")
                else None
            )
            planned = _without_interface(stored) if previous is None else None
            # The store is settled BEFORE the design: a section whose rows come
            # from a store already has its columns agreed, and asking a model to
            # bind them to step outputs invents columns out of whatever the
            # workflow happens to publish (a sheet write answers with row counts).
            store = (
                await derive_store(live.workflow_json, stored, catalog=self._catalog)
                if self._catalog is not None and stored is not None
                else None
            )
            keeps = bool((planned or {}).get("planned", {}).get("keeps")) if planned else False
            if planned is not None and (store is not None or keeps):
                designed = _from_plan(stored, store)
                log.info(
                    "section_kept_the_plan", section_id=section_id,
                    pinned=store is not None,
                )
            else:
                designed = await self._design.design(
                    section_name=section_name,
                    facts=facts,
                    template_app_spec=template_spec,
                    prior_spec=None if planned is not None else _without_interface(stored),
                    planned_spec=planned,
                )
            if planned is not None and designed.source != SpecSource.planned and deviates_from_plan(
                planned, designed.section, designed.transformer
            ):
                changed = True
                log.warning("section_design_deviates_from_plan", section_id=section_id)
        except SectionDesignError as exc:
            if previous is not None:
                # A redesign that couldn't beat validation keeps the section
                # that was working before this republish, rather than breaking
                # it — "publish never blocks" applies to the section too. The
                # lens is simply left as it stands; only the pin moves, so the
                # next publish compares against the version actually running.
                # `previous is not None` only happens after `live` was already
                # fetched successfully, so it is never None here.
                assert live is not None
                await self._repo.repin_source(
                    section_id=section_id,
                    workflow_id=workflow_id,
                    workflow_version_id=live.workflow_version_id,
                    content_sha256=fingerprint,
                )
                await self._repo.flag_needs_review(section_id)
                log.warning(
                    "section_redesign_kept_prior", section_id=section_id, error=str(exc)
                )
                return
            # A design failure is this section's problem, not the app's, and it
            # is honest: the user sees the reason and can retry.
            log.error("section_design_failed", section_id=section_id, error=str(exc))
            await self._repo.mark_section_failed(section_id, str(exc))
            return

        spec = designed.section.model_dump(mode="json", by_alias=True)
        # The author's layout outlives the design: the view it chose and the
        # stages the plan named are not the model's to re-decide.
        for key in ("view", "planned", "relations"):
            if stored is not None and stored.get(key) is not None:
                spec.setdefault(key, stored[key])
        # A designed section still needs its store half; a planned one has it.
        if getattr(designed.transformer, "store", None) is None and self._catalog is not None:
            designed.transformer.store = await derive_store(
                live.workflow_json, spec, catalog=self._catalog
            )
        # The planned screen rides onto the design, minus what the real
        # columns and store cannot feed — each drop is a review note.
        review = None
        try:
            review = replan_interface(
                stored or {}, designed.section, designed.transformer, name=section_name, facts=facts,
            )
        except Exception:  # noqa: BLE001 — a stale planned screen never blocks the design
            log.exception("interface_replan_failed", section_id=section_id)
        if review is not None:
            spec.update(review.interface.model_dump(mode="json", by_alias=True, exclude_none=True))
            if review.notes:
                spec["review_notes"] = [note.message for note in review.notes]
                changed = True
                log.warning(
                    "interface_replanned", section_id=section_id,
                    notes=[note.message for note in review.notes],
                )
        await self._repo.store_section_design(
            section_id=section_id,
            account_id=account_id,
            workflow_id=workflow_id,
            workflow_version_id=live.workflow_version_id,
            archetype=designed.section.archetype,
            spec=spec,
            transform=designed.transformer.model_dump(mode="json", by_alias=True),
            source=designed.source,
            content_sha256=fingerprint,
            needs_review=changed,
        )
        log.info(
            "section_designed",
            section_id=section_id,
            source=designed.source,
            archetype=designed.section.archetype,
        )

    async def _reused(
        self, section_id: str, workflow_id: str, live: Any, fingerprint: str
    ) -> bool:
        """Keep the existing lens when the document hash is unchanged.

        A republish that changed nothing must not cost a model call, and
        re-authoring would also churn labels the user is used to. With ONE lens
        per section there is no transform to copy forward — only the feed's
        record of which version it is designed against moves.
        """
        if await self._repo.source_fingerprint(section_id, workflow_id) != fingerprint:
            return False
        await self._repo.repin_source(
            section_id=section_id,
            workflow_id=workflow_id,
            workflow_version_id=live.workflow_version_id,
            content_sha256=fingerprint,
        )
        log.info("section_design_reused", section_id=section_id)
        return True
