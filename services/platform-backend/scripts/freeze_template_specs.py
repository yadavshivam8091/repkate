"""Author each curated template's app spec once, review it, freeze it.

A template's workflow never changes, so the spec derived from it never changes
either — authoring it per install pays a model call, a wait, and a risk of
drift for an answer that is knowable in advance. `SectionDesignService` already
prefers a frozen spec and short-circuits the agent when one exists
(`workflow_template.app_spec_json`); no template has one yet, which is the only
reason installs still call a model.

Two jobs, one pass, because they are the same work:

    --dry-run   author every template and PRINT what came out.
                The convergence view: does the model pick the right archetype,
                the right subject, business words for the labels? PHASES calls
                this the gate before authoring is offered for custom workflows.

    --write     persist those specs to `workflow_template.app_spec_json`.
                Gallery installs then copy instead of calling a model — free,
                instant, and identical for every account.

Usage:

    uv run python -m scripts.freeze_template_specs --dry-run
    uv run python -m scripts.freeze_template_specs --dry-run --template gst-filing-assistant
    uv run python -m scripts.freeze_template_specs --write

Read-only unless `--write` is passed. It never creates workflows or apps — the
facts come straight off the template document, which is what installing would
derive them from anyway.

A template whose document does not validate is REPORTED, not skipped silently:
an unauthorable template is a content bug, and the count is the useful number.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, update

from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory
from repkate_backend.modules.workflow_app_service.spec.service import (
    SectionDesignError,
    SectionDesignService,
)
from repkate_backend.modules.workflow_service.app_spec.adapter import WorkflowFactsAdapter
from repkate_backend.modules.workflow_service.catalog.adapters import (
    CapabilityCatalogPostgresRepository,
)
from repkate_backend.modules.workflow_service.catalog.service import (
    CapabilityCatalogService,
)
from repkate_backend.modules.workflow_service.definition.models import WorkflowTemplate


@dataclass
class Outcome:
    """One template's result — enough to judge it without opening the JSON."""

    template_id: str
    name: str
    ok: bool
    archetype: str = ""
    entity_label: str = ""
    subject: str = ""
    columns: str = ""
    action: str = ""
    spec: dict[str, Any] | None = None
    error: str = ""


def _summarise(designed: Any) -> dict[str, str]:
    """The handful of fields a human actually reviews."""
    section = designed.section.model_dump(mode="json")
    transformer = designed.transformer.model_dump(mode="json")
    columns = section.get("columns") or []
    return {
        "archetype": str(section.get("archetype") or ""),
        "entity_label": str(section.get("entity_label") or section.get("title") or ""),
        # The subject ref is the single most failure-prone field: point it at a
        # cron tick and every row keys on nothing (the bug found 2026-08-14).
        "subject": str((transformer.get("out") or {}).get("subject") or ""),
        "columns": " · ".join(str(column.get("label") or "") for column in columns),
        "action": str((section.get("action") or {}).get("label") or ""),
    }


async def _author_one(
    template: WorkflowTemplate,
    *,
    facts_adapter: WorkflowFactsAdapter,
    design: SectionDesignService,
) -> Outcome:
    document = template.workflow_json or {}
    name = template.name or template.id
    try:
        facts = await facts_adapter.facts_for(document)
        designed = await design.design(section_name=name, facts=facts)
    except SectionDesignError as exc:
        return Outcome(template.id, name, ok=False, error=str(exc))
    except Exception as exc:  # noqa: BLE001 — a bad template must not stop the sweep
        return Outcome(template.id, name, ok=False, error=f"{type(exc).__name__}: {exc}")

    return Outcome(
        template.id,
        name,
        ok=True,
        **_summarise(designed),
        spec={
            "section": designed.section.model_dump(mode="json"),
            "transformer": designed.transformer.model_dump(mode="json"),
        },
    )


def _report(outcomes: list[Outcome]) -> None:
    good = [row for row in outcomes if row.ok]
    bad = [row for row in outcomes if not row.ok]
    print(f"\n{len(good)}/{len(outcomes)} templates authored a spec\n")
    for row in good:
        print(f"── {row.name}  [{row.template_id}]")
        print(f"   archetype    {row.archetype}")
        print(f"   entity       {row.entity_label}")
        print(f"   subject      {row.subject}")
        print(f"   columns      {row.columns}")
        print(f"   action       {row.action}")
    if bad:
        print(f"\n{len(bad)} could not be authored — content bugs, not skips:\n")
        for row in bad:
            print(f"── {row.name}  [{row.template_id}]\n   {row.error}")

    trackers = sum(1 for row in good if row.archetype == "tracker")
    # A subject that is empty or reads off a `logic.*` trigger keys rows on a
    # scheduled tick, which identifies nothing.
    suspect = [row for row in good if row.archetype == "tracker" and not row.subject]
    print(f"\ntracker {trackers} · utility {len(good) - trackers}")
    if suspect:
        print(f"WARNING: {len(suspect)} tracker(s) with no subject: "
              f"{', '.join(row.template_id for row in suspect)}")


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true", help="author and print, write nothing")
    group.add_argument("--write", action="store_true", help="persist to app_spec_json")
    parser.add_argument("--template", action="append", help="limit to these template ids")
    parser.add_argument("--json", help="also dump the full specs to this file")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="defaults to $DATABASE_URL",
    )
    args = parser.parse_args()

    settings = get_settings()
    if args.database_url:
        # A one-off override; everything else (pool sizing, timeouts) stays as
        # the app configures it, so the sweep behaves like the real thing.
        settings = settings.model_copy(update={"database_url": args.database_url})
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)

    catalog = CapabilityCatalogService(CapabilityCatalogPostgresRepository(session_factory))
    facts_adapter = WorkflowFactsAdapter(catalog)
    # Imported here so `--help` works without the LLM adapter's settings.
    from repkate_backend.modules.workflow_app_service.spec.agents.author import (
        SectionAuthorAgent,
    )
    from repkate_backend.shared.llm import resolve_adapter

    design = SectionDesignService(
        SectionAuthorAgent(resolve_adapter(settings.authoring_llm, caller="app_spec"))
    )

    async with session_factory() as db:
        query = select(WorkflowTemplate)
        if args.template:
            query = query.where(WorkflowTemplate.id.in_(args.template))
        templates = list((await db.execute(query)).scalars().all())

    if not templates:
        print("No templates matched.")
        return 1

    print(f"Authoring {len(templates)} template(s)…")
    outcomes = [
        await _author_one(template, facts_adapter=facts_adapter, design=design)
        for template in templates
    ]
    _report(outcomes)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(
                {row.template_id: row.spec for row in outcomes if row.spec}, handle, indent=2
            )
        print(f"\nspecs written to {args.json}")

    if args.write:
        written = 0
        async with session_factory() as db:
            for row in outcomes:
                if row.spec is None:
                    continue
                await db.execute(
                    update(WorkflowTemplate)
                    .where(WorkflowTemplate.id == row.template_id)
                    .values(app_spec_json=row.spec)
                )
                written += 1
            await db.commit()
        print(f"\nfroze {written} spec(s) — installs now copy instead of calling a model")

    await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
