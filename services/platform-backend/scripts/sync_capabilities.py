"""Import hand-curated capability documents into the capability catalog.

Each input document is one capability action (the same reviewed execution JSON
the connector service imports), plus the provider's connection details — read
once per provider, from whichever document names it first.

Example::

    python scripts/sync_capabilities.py --input "capabilities/*.json"
"""

from __future__ import annotations

import argparse
import asyncio
import glob
import json
import sys
from pathlib import Path
from typing import Any

# Resolve application module import order before importing workflow catalog pieces.
from repkate_backend.main import create_app

create_app()

from sqlalchemy import select  # noqa: E402

from repkate_backend.core.config import get_settings  # noqa: E402
from repkate_backend.db.session import create_engine, create_session_factory  # noqa: E402
from repkate_backend.modules.workflow_service.catalog.models import (  # noqa: E402
    CapabilityProvider,
    CapabilityProviderAction,
)


def _load_documents(patterns: list[str]) -> list[dict[str, Any]]:
    paths = sorted({Path(p) for pattern in patterns for p in glob.glob(pattern)})
    if not paths:
        raise ValueError(f"no capability documents matched {patterns!r}")
    documents = []
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"{path} must contain a JSON object")
        documents.append(payload)
    return documents


async def _import_documents(
    session_factory: Any, documents: list[dict[str, Any]]
) -> tuple[int, int]:
    providers_created = 0
    actions_created = 0
    async with session_factory() as session, session.begin():
        provider_ids: dict[str, int] = {}
        for doc in documents:
            provider_name = doc["provider"]
            if provider_name not in provider_ids:
                provider = await session.scalar(
                    select(CapabilityProvider).where(CapabilityProvider.name == provider_name)
                )
                if provider is None:
                    provider = CapabilityProvider(name=provider_name)
                    session.add(provider)
                    providers_created += 1
                provider.display_name = doc.get("display_name", provider_name.title())
                provider.description = doc.get("provider_description", "")
                provider.icon_url = doc.get("icon_url")
                provider.category = doc.get("category", "connector")
                provider.display_category = doc.get("display_category", "Other")
                provider.long_description = doc.get("long_description", "")
                provider.show_on_ui = doc.get("show_on_ui", False)
                provider.featured_tier = doc.get("featured", "f3")
                provider.connection = doc["connection"]
                provider.connection_specs = doc.get("connection_specs", [])
                await session.flush()
                provider_ids[provider_name] = provider.id

            version = doc.get("version", "1")
            action = await session.scalar(
                select(CapabilityProviderAction).where(
                    CapabilityProviderAction.capability_ref == doc["capability_ref"],
                    CapabilityProviderAction.version == version,
                )
            )
            if action is None:
                action = CapabilityProviderAction(
                    provider_id=provider_ids[provider_name],
                    capability_ref=doc["capability_ref"],
                    version=version,
                )
                session.add(action)
                actions_created += 1
            action.provider_id = provider_ids[provider_name]
            action.action = doc["action"]
            action.type = doc.get("type", "action")
            action.category = doc.get("category", "connector")
            action.description = doc.get("description", "")
            action.tags = doc.get("tags", [])
            action.input_schema = doc["input_schema"]
            action.output_schema = doc["output_schema"]
            action.safety = doc.get("safety", {})
            action.executor = doc["executor"]
            action.is_default = doc.get("is_default", True)
            action.enabled = doc.get("enabled", True)
            # UI view class ("email", "message", "table", …). Only written when
            # the doc carries one, so re-syncing schemas never wipes seeded or
            # backfilled classes.
            if "capability_class" in doc:
                action.capability_class = doc["capability_class"]
            if "store" in doc:
                action.store = doc["store"]
    return providers_created, actions_created


async def run(*, input_patterns: list[str]) -> bool:
    engine = create_engine(get_settings())
    session_factory = create_session_factory(engine)
    try:
        documents = _load_documents(input_patterns)
        providers_created, actions_created = await _import_documents(session_factory, documents)
        print(
            f"Imported {len(documents)} capability document(s): "
            f"{providers_created} provider(s) created, {actions_created} action(s) created."
        )
        return True
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Import hand-curated capability documents")
    parser.add_argument(
        "--input",
        required=True,
        action="append",
        help="glob pattern for capability document(s) to import; repeatable",
    )
    args = parser.parse_args()
    try:
        ok = asyncio.run(run(input_patterns=args.input))
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
