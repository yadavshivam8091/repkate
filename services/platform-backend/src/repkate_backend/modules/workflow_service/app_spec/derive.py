"""Structure, and an honest fallback — never salience.

This module answers only questions that have a CORRECT answer the code can
compute:

* does this workflow have a stable subject? (⇒ archetype)
* which paths are bindable, which inputs are required, which steps could be
  stages?
* what does the workflow's trigger deliver?

It deliberately does NOT name things. Deciding that `gstin` means "Client", or
that `post_slack` reads as "Posted ✓", is salience — the App Spec Agent's job.
An earlier version guessed those from field names; it produced plausible
nonsense and crossed the line doc 11 draws: the model DECIDES, it never
DISCOVERS, and code discovers without deciding.

There is deliberately NO fallback spec. An app whose section was never
authored is not a lesser app, it is a broken promise: generic labels
("Item", "Run Outreach") are the run-monitor problem wearing different words.
Authoring either succeeds or the create fails loudly and is retried.
"""

from __future__ import annotations

from typing import Any

from .facts import FactsSheet

#: Types that can carry an identity. A boolean or an object never can.
SUBJECT_TYPES = frozenset({"string", "integer", "number"})

#: Steps whose completion is not a business milestone.
_NON_STAGE_AFFORDANCES = frozenset({"control"})


# ── Structure: the facts the agent is allowed to decide from ────────────────


def _delivers_a_subject(capability_ref: str) -> bool:
    """Whether a trigger's payload can identify a THING.

    A clock cannot. `logic.schedule.cron` fires on time and its output describes
    the tick, so offering it as a subject candidate makes every scheduled
    workflow look like a tracker and hands the model a key that names nothing —
    observed live: a section keyed on `trigger_1.output.result`, which no row
    could ever resolve. Event triggers (an email, a message, a webhook) DO carry
    an identity, which is why they stay.
    """
    return not capability_ref.startswith("logic.")


def trigger_fields_of(
    workflow_json: dict[str, Any], trigger_schemas: dict[str, Any]
) -> list[str]:
    """Refs for what the workflow's triggers deliver — the best subject source.

    A trigger's payload is addressed exactly like a step's output
    (`steps.<trigger_id>.output.<field>`), which is the grammar the validator
    and the engine share; there is no separate `trigger` root.
    """
    refs: list[str] = []
    for trigger in workflow_json.get("triggers") or []:
        if not isinstance(trigger, dict) or not trigger.get("id"):
            continue
        ref = trigger.get("capabilityRef") or trigger.get("capability_ref") or ""
        if not _delivers_a_subject(str(ref)):
            continue
        schema = trigger_schemas.get(str(ref)) or {}
        properties = schema.get("properties") if isinstance(schema, dict) else None
        if isinstance(properties, dict):
            trigger_id = str(trigger["id"])
            refs.extend(
                f"{{{{$.steps.{trigger_id}.output.{key}}}}}" for key in properties
            )
    return refs


def required_scalar_inputs(facts: FactsSheet) -> list[str]:
    """Required inputs that could identify a subject."""
    return [
        str(item["name"])
        for item in facts.inputs
        if item.get("name")
        and item.get("required", True)
        and str(item.get("type") or "string") in SUBJECT_TYPES
    ]


def subject_candidates(facts: FactsSheet, trigger_fields: list[str]) -> list[str]:
    """Every ref that could legally be the row identity, best source first.

    Trigger payload before inputs: a triggered workflow's subject arrives with
    the event. Optional step outputs are excluded entirely — a key that can be
    null splits or orphans rows, and a bad key both serialises ingest and
    corrupts the tracker.
    """
    refs = list(trigger_fields)
    refs += [f"{{{{$.inputs.{name}}}}}" for name in required_scalar_inputs(facts)]
    return refs


#: Identity for work with no record of its own (a scheduled summary): each
#: time it ran is one row. Only ever offered when nothing else identifies one.
OCCURRENCE_REF = "{{$.occurrence.id}}"


def utility_subject_candidates(facts: FactsSheet, trigger_fields: list[str]) -> list[str]:
    """What a section may key its rows on: the record's own identity when the
    work has one, else the occurrence — so a utility still lays out honestly."""
    return subject_candidates(facts, trigger_fields) or [OCCURRENCE_REF]


def has_stable_subject(facts: FactsSheet, trigger_fields: list[str]) -> bool:
    """Whether this workflow can honestly back a tracker. CODE decides this —
    letting the model choose yields trackers whose rows are runs in disguise."""
    return bool(subject_candidates(facts, trigger_fields))


def archetype_of(facts: FactsSheet, trigger_fields: list[str]) -> str:
    return "tracker" if has_stable_subject(facts, trigger_fields) else "utility"


def stage_steps(facts: FactsSheet) -> list[str]:
    """Steps whose completion could be a stage. Order is execution order."""
    return [
        step.id
        for step in facts.steps
        if step.affordance not in _NON_STAGE_AFFORDANCES and not step.is_condition
    ]


def approval_steps(facts: FactsSheet) -> list[str]:
    """Steps that wait on a human — these mark a row as needing attention."""
    return [step.id for step in facts.steps if step.affordance == "approval"]


def artifact_steps(facts: FactsSheet) -> list[str]:
    return [step.id for step in facts.steps if step.affordance == "file"]


def bindable_fields(facts: FactsSheet, limit: int = 24) -> dict[str, str]:
    """Scalar, non-collection outputs the agent may keep on a row: REF → type.

    Keys are the exact `{{$.steps....}}` string a spec must contain, so the
    model copies rather than composes — the one thing it reliably gets wrong.
    Capped: a row is a summary, and a longer list makes the choice worse.
    """
    out: dict[str, str] = {}
    for step in facts.steps:
        if step.affordance in {"control", "delivery"}:
            continue
        for path in step.outputs:
            if path.in_collection or path.type not in SUBJECT_TYPES:
                continue
            out[f"{{{{$.steps.{path.path}}}}}"] = path.type
            if len(out) >= limit:
                return out
    return out
