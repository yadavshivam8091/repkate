"""Seed ``workflow_template`` from a directory of workflow.v1 JSON files.

The templates are already valid workflow JSON, so they are read straight from
disk. The previous reader parsed them out of markdown fences in
``docs/templates.md``, which added a transcription step that could silently
disagree with the workflow it claimed to describe.

Every template is validated against the real ``WorkflowJson`` model AND its
capability refs are checked against the live catalog before anything is
written — an unrunnable template in the gallery is worse than a missing one.

Usage:
    uv run python scripts/seed_templates.py --dir <path>            # upsert
    uv run python scripts/seed_templates.py --dir <path> --dry-run  # validate only
    uv run python scripts/seed_templates.py --dir <path> --prune    # + delete
                                                # curated rows not in <dir>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import select

from repkate_backend.common.ids import new_id
from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory
from repkate_backend.modules.workflow_service.definition.models.workflow_template import (
    WorkflowTemplate,
)
from repkate_backend.modules.workflow_service.definition.schemas.workflow_json import WorkflowJson

#: Namespaces the platform provides itself — never a user connection.
BUILT_IN = ("agent.", "human.", "logic.", "transform.", "browser.")


def _trigger_kind(triggers: list[dict[str, Any]]) -> str:
    """What starts this template, for the gallery's "Trigger" line.

    A `WorkflowTrigger` carries `{id, capabilityRef, input}` and no `type`, so
    reading `.get("type")` off it labelled every template `manual` — including
    the scheduled ones, whose whole selling point is that nobody has to press
    anything. Activation dispatches on the ref, so the ref is what to read.

    `triggers` is a list and several are allowed: a notice that arrives by email
    OR on WhatsApp starts the same run. Reading only `triggers[0]` would describe
    such a template by whichever entry happened to be written first, so every
    entry is summarised.
    """
    if not triggers:
        return "manual"
    kinds: list[str] = []
    for trigger in triggers:
        ref = trigger.get("capabilityRef", "")
        kind = "schedule" if ref == "logic.schedule.cron" else ("event" if ref else "manual")
        if kind not in kinds:
            kinds.append(kind)
    return "+".join(kinds)


def summarise(doc: dict[str, Any]) -> dict[str, Any]:
    """The shape the preview page needs, derived so it cannot drift."""
    steps = doc.get("steps", [])
    kinds = Counter(s.get("capabilityRef", "").split(".", 1)[0] for s in steps)

    connectors: list[str] = []
    for step in steps:
        ref = step.get("capabilityRef", "")
        if ref.startswith(BUILT_IN):
            continue
        provider = step.get("provider") or (ref.split(".")[1] if "." in ref else "")
        if provider and provider not in connectors:
            connectors.append(provider)

    return {
        "required_connectors": connectors,
        "trigger": _trigger_kind(doc.get("triggers") or []),
        "step_count": len(steps),
        # Enough for the preview to render the flow without fetching workflow_json
        # and re-deriving it in the browser.
        "steps": [
            {
                "id": s.get("id"),
                "label": s.get("name") or s.get("id"),
                "kind": s.get("capabilityRef", "").split(".", 1)[0],
                "capability_ref": s.get("capabilityRef"),
                "provider": s.get("provider"),
            }
            for s in steps
        ],
        "human_approval_gates": kinds.get("human", 0),
        "ai_agent_steps": kinds.get("agent", 0),
        "browser_steps": kinds.get("browser", 0),
    }


async def known_refs(session: Any) -> set[str]:
    """Capability refs the catalog can actually resolve."""
    from sqlalchemy import text

    rows = await session.execute(text("SELECT capability_ref FROM capability_providers_action"))
    return {r[0] for r in rows}


def load(directory: Path) -> list[dict[str, Any]]:
    """Read each workflow document plus its authored metadata.

    Description, category and tags live in `metadata.json`, not in the workflow
    document: WorkflowJson sets extra="forbid", so carrying them inside the doc
    would make every template invalid. They are template-row fields anyway —
    how a template is presented is not part of what it executes.
    """
    meta_path = directory / "metadata.json"
    raw = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    # Tolerate both the wrapped and flat shapes so an older file still seeds.
    meta = raw.get("templates", raw)
    categories = set(raw.get("_categories") or {})

    out = []
    for path in sorted(directory.glob("tmpl_*.json")):
        doc = json.loads(path.read_text())
        m = meta.get(path.stem, {})
        slug = path.stem[5:].replace("_", "-")
        out.append({
            "path": path,
            "slug": slug,
            "name": doc.get("name") or slug,
            "description": m.get("description"),
            "category": m.get("category") or "workflow",
            "version": str(doc.get("version") or "1.0.0"),
            "workflow_json": doc,
            "tags": m.get("tags", []),
            "estimated_time": m.get("estimated_time") or m.get("estimatedTime"),
            "outcome": m.get("outcome"),
            "is_featured": bool(m.get("is_featured")),
            #: Absent means visible. Only an explicit false hides a template, so
            #: adding the key to one entry cannot accidentally hide the rest.
            "visible": bool(m.get("visible", True)),
            "known_categories": categories,
        })
    return out


async def seed(directory: Path, *, dry_run: bool, prune: bool) -> int:
    templates = load(directory)
    if not templates:
        print(f"no tmpl_*.json under {directory}", file=sys.stderr)
        return 1

    factory = create_session_factory(create_engine(get_settings()))
    async with factory() as session:
        catalog = await known_refs(session)

        invalid, unresolved = [], Counter()
        for t in templates:
            try:
                WorkflowJson.model_validate(t["workflow_json"])
            except Exception as exc:  # noqa: BLE001 — reported, not raised
                invalid.append((t["slug"], f"{type(exc).__name__}: {str(exc)[:120]}"))
            for step in t["workflow_json"].get("steps", []):
                ref = step.get("capabilityRef", "")
                # Built-ins live in catalog/ as files, not necessarily seeded yet.
                if ref and not ref.startswith(BUILT_IN) and ref not in catalog:
                    unresolved[ref] += 1

        known = next((t["known_categories"] for t in templates if t["known_categories"]), set())
        if known:
            for t in templates:
                if t["category"] not in known:
                    invalid.append((t["slug"], f"unknown category {t['category']!r}"))

        if invalid:
            print(f"INVALID workflow_json ({len(invalid)}) — nothing written:", file=sys.stderr)
            for slug, err in invalid:
                print(f"  {slug}: {err}", file=sys.stderr)
            return 1

        if unresolved:
            print(f"WARNING: {len(unresolved)} capability refs are not in the catalog.")
            print("         These templates will fail to deploy until the connector exists.")
            for ref, n in unresolved.most_common():
                print(f"           {n}x  {ref}")
            print()

        if dry_run:
            print(f"dry run — {len(templates)} templates validate")
            return 0

        existing = {
            row.slug: row
            for row in (await session.scalars(select(WorkflowTemplate))).all()
        }
        created = updated = 0

        for t in templates:
            summary = summarise(t["workflow_json"])
            metadata = {
                # `category` is also a column now — kept here so the preview API
                # and anything reading metadata_json need no migration.
                "category": t["category"],
                "tags": t["tags"],
                "estimated_time": t["estimated_time"],
                "outcome": t["outcome"],
                "is_featured": t["is_featured"],
                "visible": t["visible"],
                **summary,
            }
            #: A withheld template (visible=false) is a draft pending review, not
            #: live. Deriving status from that one flag makes the ops list, its
            #: status filter and the customer gallery (which requires
            #: status=="active") all agree — instead of every row reading
            #: "active" while only a handful are actually shown.
            status_value = "active" if t["visible"] else "draft"
            row = existing.get(t["slug"])
            if row is None:
                session.add(WorkflowTemplate(
                    id=new_id("workflow_template"),
                    slug=t["slug"], name=t["name"], description=t["description"],
                    category=t["category"],
                    version=t["version"], status=status_value, source="curated",
                    workflow_json=t["workflow_json"],
                    portals_json=summary["required_connectors"],
                    metadata_json=metadata,
                ))
                created += 1
            else:
                row.name, row.description = t["name"], t["description"]
                row.category = t["category"]
                row.version, row.status, row.source = t["version"], status_value, "curated"
                row.workflow_json = t["workflow_json"]
                row.portals_json = summary["required_connectors"]
                row.metadata_json = metadata
                updated += 1

        removed = 0
        if prune:
            keep = {t["slug"] for t in templates}
            for slug, row in existing.items():
                # Only curated rows: an account's own saved template is not ours
                # to delete just because it is absent from this directory.
                if slug not in keep and row.source == "curated" and row.account_id is None:
                    await session.delete(row)
                    removed += 1

        await session.commit()
        print(f"created {created} · updated {updated} · removed {removed}")
        print(f"categories: {dict(Counter(t['category'] for t in templates))}")
        return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--prune", action="store_true",
                    help="delete curated templates absent from --dir")
    args = ap.parse_args()
    raise SystemExit(asyncio.run(seed(args.dir, dry_run=args.dry_run, prune=args.prune)))


if __name__ == "__main__":
    main()
