"""One JSON Schema for the whole grammar — the frontend's zod catalog is
checked against it by a golden test, and author guidance is generated from
its descriptions and examples."""

from __future__ import annotations

import json
from typing import Any

from .blocks import Interface


def interface_schema() -> dict[str, Any]:
    schema = Interface.model_json_schema(by_alias=True, mode="validation")
    schema["title"] = "interface.v2"
    return json.loads(json.dumps(schema, sort_keys=True))
