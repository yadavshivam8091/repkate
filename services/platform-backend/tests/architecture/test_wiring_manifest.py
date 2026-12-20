"""Architecture guardrail — every service singleton must stay WIRED after a build.

The #1 silent risk in the service-consolidation refactor is a port that used to
be wired going ``None`` because a merged ``module.py`` registered in the wrong
order or a ``getattr(app.state, "_x", None)`` lookup stopped resolving. Nothing
crashes — a feature just quietly stops (e.g. events stop publishing).

This turns that silent failure LOUD: it builds the app offline and asserts every
service singleton in the committed manifest is present on ``app.state`` and
non-None. A merge that drops a port fails here with the exact key.

Update the manifest ONLY when a service is intentionally removed/renamed:

    uv run python -m tests.architecture.test_wiring_manifest --update
"""

from __future__ import annotations

import sys
from pathlib import Path

_MANIFEST = Path(__file__).parent / "wiring_manifest.golden.txt"


def current_wiring() -> dict[str, bool]:
    """Build the app offline; return {service_key: is_non_none} for _ singletons."""
    from repkate_backend.main import create_app

    state = create_app().state._state  # noqa: SLF001 — the underlying attr dict
    return {
        k: state[k] is not None
        for k in state
        if k.startswith("_") and not k.startswith("__")
    }


def manifest_keys() -> list[str]:
    return [line for line in _MANIFEST.read_text().splitlines() if line.strip()]


def test_every_manifest_service_is_wired() -> None:
    wiring = current_wiring()
    missing = [k for k in manifest_keys() if k not in wiring]
    none_wired = [k for k in manifest_keys() if wiring.get(k) is False]
    assert not (missing or none_wired), (
        "A service singleton lost its wiring — a merge likely broke registration "
        "order or a getattr lookup.\n"
        f"  MISSING from app.state ({len(missing)}): {missing}\n"
        f"  present but None ({len(none_wired)}): {none_wired}\n"
        "If a service was intentionally removed/renamed, update the manifest with --update."
    )


if __name__ == "__main__":
    if "--update" in sys.argv:
        wiring = current_wiring()
        keys = sorted(k for k, ok in wiring.items() if ok)
        _MANIFEST.write_text("\n".join(keys) + "\n")
        print(f"updated wiring manifest: {len(keys)} service singletons")
    else:
        for k, ok in sorted(current_wiring().items()):
            print(f"{'OK ' if ok else 'NONE'} {k}")
