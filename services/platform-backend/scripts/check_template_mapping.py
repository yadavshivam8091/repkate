"""Run the publish-time mapping validator over a directory of template documents.

``seed_templates.py --dry-run`` checks the schema and that every ``capabilityRef``
exists. It does not check the mappings, so a template can seed cleanly and then
fail the moment anyone tries to deploy it — which is the worst place to find out.
This runs the same ``WorkflowMappingValidator`` the publish path runs, against the
live catalog, so those errors surface while the document is still being written.

Usage:
    uv run python scripts/check_template_mapping.py --dir catalog/templates
    uv run python scripts/check_template_mapping.py --file <one document>

Exit code is the number of documents with errors, so it drops straight into CI.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import text

from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory
from repkate_backend.modules.workflow_service.catalog.entry import CapabilityCatalogEntry
from repkate_backend.modules.workflow_service.catalog.mapping import WorkflowMappingValidator
from repkate_backend.modules.workflow_service.definition.operations_service import _SOFT_CODES

_ENTRY_QUERY = text(
    """
    SELECT a.capability_ref, a.version, p.name AS provider, a.action, a.type,
           a.category, p.connection, p.display_name, p.icon_url, a.description,
           a.tags, a.input_schema, a.output_schema, a.safety, a.executor,
           a.is_default, a.capability_class
      FROM capability_providers_action a
      JOIN capability_providers p ON p.id = a.provider_id
     WHERE a.capability_ref = ANY(:refs)
    """
)


def document_refs(doc: dict[str, Any]) -> set[str]:
    """Every capability the document names — triggers included."""
    refs = {t.get("capabilityRef") for t in doc.get("triggers") or []}
    refs |= {s.get("capabilityRef") for s in doc.get("steps") or []}
    return {ref for ref in refs if isinstance(ref, str)}


async def load_entries(refs: set[str]) -> list[CapabilityCatalogEntry]:
    engine = create_engine(get_settings())
    try:
        factory = create_session_factory(engine)
        async with factory() as session:
            rows = (await session.execute(_ENTRY_QUERY, {"refs": sorted(refs)})).mappings().all()
    finally:
        await engine.dispose()

    return [
        CapabilityCatalogEntry(
            capability_ref=row["capability_ref"],
            version=row["version"],
            provider=row["provider"],
            action=row["action"],
            type=row["type"],
            category=row["category"],
            connection=row["connection"],
            connection_spec=None,
            display_name=row["display_name"],
            icon_url=row["icon_url"],
            description=row["description"] or "",
            tags=row["tags"] or [],
            input_schema=row["input_schema"] or {},
            output_schema=row["output_schema"] or {},
            safety=row["safety"],
            executor=row["executor"] or {},
            is_default=row["is_default"],
            capability_class=row["capability_class"],
        )
        for row in rows
    ]


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dir", type=Path, help="directory of tmpl_*.json documents")
    group.add_argument("--file", type=Path, help="a single document")
    args = parser.parse_args()

    paths = sorted(args.dir.glob("tmpl_*.json")) if args.dir else [args.file]
    if not paths:
        print("no template documents found")
        return 0

    documents = {path: json.loads(path.read_text()) for path in paths}
    refs: set[str] = set()
    for doc in documents.values():
        refs |= document_refs(doc)
    entries = await load_entries(refs)
    known = {entry.capability_ref for entry in entries}

    validator = WorkflowMappingValidator()
    failed = 0
    soft_total = 0
    for path, doc in documents.items():
        absent = sorted(document_refs(doc) - known)
        result = validator.validate(doc, entries)
        errors = list(getattr(result, "errors", []) or [])
        # `required_missing` / `unknown_step` are SOFT: the publish path turns them
        # into setup questions rather than rejecting the workflow. Counting them as
        # failures makes a template that merely needs a blank filled look broken.
        hard = [e for e in errors if e.code not in _SOFT_CODES]
        soft = len(errors) - len(hard)
        soft_total += soft
        if not hard and not absent:
            note = f"  ({soft} setup questions)" if soft else ""
            print(f"ok    {path.name}{note}")
            continue
        failed += 1
        print(f"FAIL  {path.name}  ({len(hard)} blocking, {soft} setup questions)")
        for ref in absent:
            print(f"        not in catalog: {ref}")
        for error in hard:
            print(f"        {error.code}: {error.op_id}.{error.where} — {error.message}")

    passed = len(documents) - failed
    print(f"\n{passed}/{len(documents)} deployable · {soft_total} setup questions across the set")
    return failed


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
