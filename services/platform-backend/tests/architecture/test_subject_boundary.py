"""A session's subject is resolved ONCE, at the boundary, and passed inward.

The app rail and the workflow rail share one runtime on purpose — one card
grammar, one approval gate, one stream. What keeps that from rotting into a
tangle is that NOTHING downstream asks "which scope am I?": every difference
between the rails is a field or hook on `SessionSubject`, so adding a rail is
a new registry entry, never a new `if` in a deeper file.

This test is the fence. It fails the moment someone writes `scope == "app"`
(or `kind == ...`) anywhere but the two places allowed to know.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path("src/repkate_backend/modules/conversation_service_v1")

#: The registry itself, and the repository's query filters (a WHERE clause on
#: the scope column is data access, not a behavioral branch).
_SCOPE_ALLOWED = {
    _ROOT / "subjects" / "__init__.py",
    _ROOT / "repository.py",
}
#: The classifier that PRODUCES the kind may read its own decision.
_KIND_ALLOWED = {
    _ROOT / "agents" / "kind" / "agent.py",
}

_SCOPE_BRANCH = re.compile(
    r"""\bscope\s*(==|!=|\bin\b)|==\s*["'](app|workflow|control_plane|assistant)["']"""
)
_KIND_BRANCH = re.compile(r'''\bkind\s*(==|!=)\s*["']''')


def _offenders(pattern: re.Pattern[str], allowed: set[Path]) -> list[str]:
    found: list[str] = []
    for path in sorted(_ROOT.rglob("*.py")):
        if path in allowed:
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            code = line.split("#", 1)[0]
            if pattern.search(code):
                found.append(f"{path}:{lineno}: {line.strip()}")
    return found


def test_no_scope_branches_outside_the_subject_registry() -> None:
    assert not (bad := _offenders(_SCOPE_BRANCH, _SCOPE_ALLOWED)), (
        "scope is decided once in subjects/ — add a SessionSubject field, not a branch:\n"
        + "\n".join(bad)
    )


def test_no_kind_branches_outside_the_classifier() -> None:
    assert not (bad := _offenders(_KIND_BRANCH, _KIND_ALLOWED)), (
        "kind routes through subject.authoring_route — not a branch:\n" + "\n".join(bad)
    )


def test_every_subject_field_is_set_explicitly() -> None:
    """No defaults on the registry: a new trait must be decided for EVERY rail,
    or `replace()` silently hands the app rail the workflow rail's behavior."""
    from dataclasses import MISSING, fields

    from repkate_backend.modules.conversation_service_v1.subjects import SessionSubject

    defaulted = [f.name for f in fields(SessionSubject) if f.default is not MISSING]
    assert not defaulted, f"SessionSubject fields with defaults: {defaulted}"
