"""Apply a transformer's `out` half — run results become one business row.

Pure functions: given a transformer, a run's inputs/outputs and its step
outcomes, produce the row to store. No I/O, so the mapping is testable on its
own and the worker stays a thin shell.

Resolution is deliberately total — a missing value yields None rather than
raising. A workflow can legitimately not reach a step, and a row that renders
an empty cell is honest; one that fails the whole write is not.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .contracts import Transformer

_REF = re.compile(r"^\{\{\$\.(?P<root>inputs|steps|occurrence)\.(?P<path>[^}]+)\}\}$")

#: The row identity for work that has no record of its own (a weekly summary):
#: each time it ran is one row, keyed by the run itself.
OCCURRENCE_REF = "{{$.occurrence.id}}"


@dataclass(frozen=True)
class RunFacts:
    """What one finished run knows about itself, in plain data."""

    inputs: dict[str, Any]
    #: step id → that step's output object.
    outputs: dict[str, dict[str, Any]]
    #: step id → terminal status ("completed", "failed", …).
    step_status: dict[str, str]
    #: The run's own id — the identity of one occurrence of record-less work.
    occurrence_id: str = ""


def resolve(ref: str, facts: RunFacts) -> Any:
    """Resolve one `{{$.root.path}}` reference. None when it isn't there."""
    match = _REF.match(ref.strip())
    if not match:
        return None
    root, path = match.group("root"), match.group("path")
    if root == "inputs":
        return _dig(facts.inputs, path.split("."))
    if root == "occurrence":
        return facts.occurrence_id or None if path == "id" else None
    # steps.<step_id>.output.<field...>
    parts = path.split(".")
    if len(parts) < 2 or parts[1] != "output":
        return None
    return _dig(facts.outputs.get(parts[0]) or {}, parts[2:])


def _dig(source: Any, parts: list[str]) -> Any:
    for part in parts:
        if not isinstance(source, dict):
            return None
        source = source.get(part)
    return source


@dataclass(frozen=True)
class Row:
    subject_key: str
    doc: dict[str, Any]
    state: str


def build_row(transformer: Transformer, facts: RunFacts) -> Row | None:
    """The row this run contributes, or None when it has no identity.

    A run whose subject didn't resolve is not an error — it simply cannot be
    placed, so it is skipped rather than stored under a made-up key.
    """
    out = transformer.out
    subject = resolve(out.subject, facts)
    if subject is None or subject == "":
        return None

    stage = stage_label = None
    state = "ok"
    # Last reached stage wins: stages are authored in execution order, so the
    # furthest one the run actually completed is where the subject stands.
    for rule in out.stages:
        if facts.step_status.get(rule.step) == "completed":
            stage, stage_label, state = rule.stage, rule.label, rule.state

    if any(status == "failed" for status in facts.step_status.values()):
        state = "attention"

    fields = {
        label: value
        for label, ref in out.fields.items()
        if (value := resolve(ref, facts)) is not None
    }
    doc: dict[str, Any] = {"fields": fields}
    if out.title:
        title = resolve(out.title, facts)
        if title is not None:
            doc["title"] = str(title)
    if stage:
        doc["stage"] = stage
        doc["stage_label"] = stage_label

    return Row(subject_key=str(subject), doc=doc, state=state)
