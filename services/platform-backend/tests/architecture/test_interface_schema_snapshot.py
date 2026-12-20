"""Architecture guardrail — the interface.v2 grammar's JSON Schema is the
contract the frontend's zod catalog mirrors. Any change is deliberate:

    uv run python -m tests.architecture.test_interface_schema_snapshot --update
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_GOLDEN = Path(__file__).parent / "interface_schema.golden.json"


def current_schema() -> str:
    from repkate_backend.modules.workflow_app_service.spec.grammar.schema import interface_schema

    return json.dumps(interface_schema(), indent=2, sort_keys=True) + "\n"


def test_interface_schema_matches_golden() -> None:
    assert current_schema() == _GOLDEN.read_text(), (
        "interface.v2 schema drifted from the golden. If intentional, regenerate with --update "
        "and mirror the change in the frontend catalog."
    )


if __name__ == "__main__":
    if "--update" in sys.argv:
        _GOLDEN.write_text(current_schema())
        print(f"updated golden: {len(json.loads(current_schema())['$defs'])} definitions")
    else:
        print(current_schema())
