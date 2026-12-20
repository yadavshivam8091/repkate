"""Architecture guardrail — every background worker must stay REGISTERED.

The wiring manifest covers ``app.state`` service singletons, but not background
workers (``BaseModule.workers()``). Merging module assemblies risks silently
dropping a worker — e.g. the run engine's command worker or a sweep — which no
request-path test would catch. This builds the app offline, collects every
module's ``workers()``, and asserts the set matches the committed manifest.

Update ONLY when a worker is intentionally added/removed/renamed:

    uv run python -m tests.architecture.test_workers_manifest --update
"""

from __future__ import annotations

import sys
from pathlib import Path

_MANIFEST = Path(__file__).parent / "workers_manifest.golden.txt"


def current_workers() -> list[str]:
    """Build the app offline; return the sorted set of worker class names across
    every registered module."""
    from repkate_backend.main import create_app

    app = create_app()
    names: list[str] = []
    for module in app.state.modules:
        for worker in module.workers() or []:
            names.append(type(worker).__name__)
    return sorted(names)


def manifest_workers() -> list[str]:
    return [line for line in _MANIFEST.read_text().splitlines() if line.strip()]


def test_worker_set_matches_manifest() -> None:
    current = sorted(current_workers())
    golden = sorted(manifest_workers())
    missing = [w for w in golden if w not in current]
    added = [w for w in current if w not in golden]
    assert current == golden, (
        "The background-worker set changed — a merge may have dropped or duplicated "
        "a worker (e.g. the run-engine command worker or a sweep).\n"
        f"  MISSING ({len(missing)}): {missing}\n"
        f"  ADDED ({len(added)}): {added}\n"
        "If intentional, regenerate the manifest with --update."
    )


if __name__ == "__main__":
    if "--update" in sys.argv:
        workers = current_workers()
        _MANIFEST.write_text("\n".join(workers) + "\n")
        print(f"updated workers manifest: {len(workers)} workers")
    else:
        print("\n".join(current_workers()))
