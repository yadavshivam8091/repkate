"""Reading a stored workflow document forward.

There are three unrelated "versions" around a workflow, and only one of them is
this module's business:

  * ``workflow_version.version`` — an integer, ``base.version + 1`` per edit.
    The user's edit history (draft, active, lineage, content hash).
  * ``WorkflowDocument.version`` — the semver string inside the document. Carried
    for display; nothing branches on it.
  * ``schemaVersion`` — the FORMAT the document is written in. This one.

The first two version the CONTENT. This versions the CONTRACT. A workflow at
edit-version 7 is still written in whatever format it was saved in, so changing
the shape of the document means every stored row — 100s of them, including
versions pinned by live runs that will never be edited again — has to be read
forward.

Deliberately not a framework. One lookup, one loop. Activepieces carries 25
migrations because they have been shipping this format for years; we have zero,
and building an upgrade-path DSL for zero entries is scaffolding for a need that
has not arrived. What this DOES do is keep the two lineages apart: a document is
only ever run through the chain of the kind its `schemaVersion` names, so the
first workflow migration can never be applied to an agent document.

Routed through here: plan compilation (`runs/plan_router`), the edit base and
template instantiation (`definition/operations_service`), and dependency
analysis (`authoring/deterministic`). Deliberately NOT routed: the list/detail
summary helpers in `definition/schemas/responses`, which read `steps` and
`requirements` defensively enough to survive a format change and would only
gain noise from a migrate() call.

Note that only the READ path needs this. Every edit mints a new row, so an
edited workflow rewrites itself in the current format for free. The path that
genuinely depends on migration is plan compilation, which reads a *pinned*
version that may never be written again.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ..kinds import KINDS, parse
from .schemas.workflow_json import CURRENT_SCHEMA_VERSION, WorkflowDocument


class UnknownSchemaVersion(Exception):
    """A stored document declares a format this code cannot read.

    An ERROR, not a guess. Everything ever stored carries a ``schemaVersion``,
    so a document arriving without one — or with one nobody recognises — is
    corrupt or from the future, and reading it forward as if it were the oldest
    workflow is how an agent document gets workflow transformations applied to
    it. This is the one place a bad document should stop.
    """


def migrate(document: dict[str, Any]) -> dict[str, Any]:
    """Bring a stored document up to the newest version of ITS OWN lineage.

    There are two lineages, not one, and each kind owns its chain — a workflow
    migration must never run over an agent document. Both chains are empty
    today, so this is dispatch and a clear failure, nothing more.
    """
    declared = document.get("schemaVersion")
    kind = KINDS.get(declared) if isinstance(declared, str) else None
    if kind is None:
        raise UnknownSchemaVersion(
            f"schemaVersion {declared!r} is not a format this code can read"
        )
    for produces, step in kind.migrations:
        document = step(document)
        document["schemaVersion"] = produces
    return document


def load(document: dict[str, Any]) -> WorkflowDocument:
    """The one way a STORED document becomes a model: migrate, then parse.

    Every read path goes through here rather than calling ``model_validate``
    itself, so a document can never reach the compiler, the editor or a response
    in a format the code no longer understands. The parse itself belongs to
    ``workflow_service.kinds`` — callers that also need the kind ask it directly.
    """
    return parse(migrate(document))[1]


def demo() -> None:
    """Self-check: run with ``python -m …definition.document``."""
    current = {"schemaVersion": CURRENT_SCHEMA_VERSION, "steps": []}
    assert migrate(dict(current)) == current, "current documents must pass through untouched"

    bad_documents: list[dict[str, Any]] = [
        {"steps": []},
        {"schemaVersion": "workflow.v0", "steps": []},
    ]
    for bad in bad_documents:
        try:
            migrate(bad)
        except UnknownSchemaVersion:
            pass
        else:  # pragma: no cover - the assert below is the failure
            raise AssertionError(f"{bad} must not be read forward by guesswork")

    # One lineage's chain must never touch the other's document.
    applied: list[str] = []

    def _record(document: dict[str, Any]) -> dict[str, Any]:
        applied.append("ran")
        return document

    KINDS["workflow.v1"] = replace(
        KINDS["workflow.v1"], migrations=(("workflow.v1", _record),)
    )
    try:
        migrate({"schemaVersion": "agent_workflow.v1", "agent": {}})
        assert applied == [], "an agent document must not run a workflow migration"
        migrate(dict(current))
        assert applied == ["ran"], "a workflow document must run its own chain"
    finally:
        KINDS["workflow.v1"] = replace(KINDS["workflow.v1"], migrations=())
    print("document migration holds")


if __name__ == "__main__":
    demo()
