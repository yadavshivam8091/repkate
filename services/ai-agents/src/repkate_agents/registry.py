"""The prebuilt agents. One JSON file each, loaded once, served as a catalog.

A prebuilt agent and a user-created one compile identically — the only difference is
which side of the wire the definition arrived from.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from .contract import Definition

DEFINITIONS_DIR = Path(__file__).resolve().parents[2] / "definitions"


@cache
def all() -> dict[str, Definition]:
    found: dict[str, Definition] = {}
    for path in sorted(DEFINITIONS_DIR.glob("*.json")):
        definition = Definition.model_validate(json.loads(path.read_text()))
        found[definition.capability_ref] = definition
    return found


def get(capability_ref: str) -> Definition | None:
    return all().get(capability_ref)


def catalog() -> list[dict]:
    """`GET /v1/catalog`. Schemas and grants only — instructions are ours, not the
    caller's."""
    return [
        {
            "capability_ref": d.capability_ref,
            "version": "1",
            "category": "agent",
            "display_name": d.display_name,
            "description": d.description,
            "input_schema": d.input_schema,
            "output_schema": d.output_schema,
            "capabilities": [c.capability_ref for c in d.capabilities],
        }
        for d in all().values()
    ]
