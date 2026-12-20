"""Architecture guardrail — the API surface must not drift during the service
consolidation refactor.

The whole refactor is "move code + rewrite imports, change NO behavior." The
single loudest way to prove no endpoint moved, vanished, or appeared is to diff
the built app's route set against a committed golden. Any add/remove of a
``METHOD /path`` fails this test with an explicit diff.

Regenerating the golden is a DELIBERATE act (only when the API is intentionally
changed, which the refactor never does):

    uv run python -m tests.architecture.test_openapi_snapshot --update
"""

from __future__ import annotations

import sys
from pathlib import Path

_HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
_GOLDEN = Path(__file__).parent / "openapi_routes.golden.txt"


def current_routes() -> list[str]:
    """Build the app offline and return its sorted ``METHOD /path`` route set."""
    from repkate_backend.main import create_app

    schema = create_app().openapi()
    return sorted(
        f"{method.upper()} {path}"
        for path, ops in schema.get("paths", {}).items()
        for method in ops
        if method.lower() in _HTTP_METHODS
    )


def golden_routes() -> list[str]:
    return [line for line in _GOLDEN.read_text().splitlines() if line.strip()]


def test_openapi_routes_match_golden() -> None:
    current = set(current_routes())
    golden = set(golden_routes())
    added = sorted(current - golden)
    removed = sorted(golden - current)
    assert not (added or removed), (
        "API surface drifted — the refactor must not change routes.\n"
        f"  ADDED ({len(added)}): {added}\n"
        f"  REMOVED ({len(removed)}): {removed}\n"
        "If this change is intentional, regenerate the golden with --update."
    )


if __name__ == "__main__":
    if "--update" in sys.argv:
        routes = current_routes()
        _GOLDEN.write_text("\n".join(routes) + "\n")
        print(f"updated golden: {len(routes)} routes")
    else:
        print("\n".join(current_routes()))
