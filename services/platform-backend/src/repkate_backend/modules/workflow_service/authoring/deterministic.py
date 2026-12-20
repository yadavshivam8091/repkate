"""Deterministic authoring operations — no model call. Fast path for edits that don't
need an LLM (rename, literal param, schedule). Pure dict-in/dict-out.

The mutators at the bottom take the raw document and return a COPY with one thing
changed, so an edit can never half-apply onto the live document.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Protocol

from repkate_backend.core.logging import get_logger

from .scan import dependents

log = get_logger(__name__)


class DeterministicOperation(Protocol):
    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool: ...
    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]: ...


def _single_change(summary: dict[str, Any]) -> dict[str, Any] | None:
    """The one `changes` entry, or None if there isn't exactly one.

    A compound edit is where remap/ordering interact — that stays the LLM's job.
    """
    changes = summary.get("changes") or []
    return changes[0] if len(changes) == 1 and isinstance(changes[0], dict) else None


def _step_ref(change: dict[str, Any]) -> str | None:
    target = change.get("target") or {}
    return target.get("step_ref") if isinstance(target, dict) else None


def _param(change: dict[str, Any], name: str) -> Any:
    for param in change.get("parameters") or []:
        if isinstance(param, dict) and param.get("name") == name:
            return param.get("value")
    return None


def _display_name(change: dict[str, Any]) -> Any:
    """The change's `name` field; older intents carried it as a parameter."""
    return change.get("name") or _param(change, "name")


class RenameStepOperation:
    """"Rename the Slack step to Notify Team." One `rename_step` change, target set."""

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        change = _single_change(summary)
        return bool(
            change
            and change.get("action") == "rename_step"
            and _step_ref(change)
            and isinstance(_display_name(change), str)
        )

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        change = _single_change(summary)
        assert change is not None  # applies() already confirmed this
        return rename_step_by_id(raw, _step_ref(change), _display_name(change))


class RenameWorkflowOperation:
    """"Rename this workflow to Daily Digest." One `rename_workflow` change."""

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        change = _single_change(summary)
        return bool(
            change
            and change.get("action") == "rename_workflow"
            and isinstance(_display_name(change), str)
        )

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        change = _single_change(summary)
        assert change is not None
        return rename_workflow_name(raw, _display_name(change))


class SetLiteralParamOperation:
    """"Change the Slack channel to #finance." One `modify` change, every param a
    plain literal (no reference token — that's authoring's job, not a fast path's)."""

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        change = _single_change(summary)
        if not change or change.get("action") != "modify" or not _step_ref(change):
            return False
        params = change.get("parameters") or []
        return bool(params) and all(
            isinstance(p, dict) and not p.get("ref") for p in params
        )

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        change = _single_change(summary)
        assert change is not None
        step_ref = _step_ref(change)
        for param in change.get("parameters") or []:
            raw = set_step_param_literal(raw, step_ref, param["name"], param["value"])
        return raw


#: Phrases meaning "stop running on a schedule" — checked before the NL extractor,
#: which has no notion of "clear" (it only ever produces a schedule, never a
#: deliberate absence of one).
_CLEAR_SCHEDULE_PHRASES = {"none", "manual", "off", "clear", "cancel", "stop", "no schedule"}


class SetScheduleOperation:
    """"Run this every weekday at 9am" / "stop the schedule." Reads the intent's
    declared `trigger` and changes nothing else. Falls through (does not guess a
    cron) when the phrase isn't a clear-request or something
    `PhraseScheduleExtractor` can parse."""

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        if summary.get("changes"):
            return False
        text = self._phrase(summary)
        if text is None:
            return False
        return text in _CLEAR_SCHEDULE_PHRASES or self._extract(text) is not None

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        text = self._phrase(summary)
        assert text is not None  # applies() already confirmed this
        if text in _CLEAR_SCHEDULE_PHRASES:
            return set_workflow_schedule(raw, cron=None)
        schedule = self._extract(text, timezone=(summary.get("trigger") or {}).get("timezone"))
        assert schedule is not None
        return set_workflow_schedule(
            raw, cron=schedule.cron_expression, timezone=schedule.timezone,
        )

    @staticmethod
    def _phrase(summary: dict[str, Any]) -> str | None:
        """The recurrence phrase, lower-cased, or None when no schedule is declared."""
        trigger = summary.get("trigger") or {}
        if trigger.get("type") == "manual":
            return "none"
        if trigger.get("type") != "schedule":
            return None
        text = trigger.get("schedule")
        return text.strip().lower() if isinstance(text, str) and text.strip() else None

    @staticmethod
    def _extract(text: str, *, timezone: str | None = None) -> Any:
        from ..triggering import PhraseScheduleExtractor

        extractor = PhraseScheduleExtractor()
        if timezone:
            return extractor.extract(text, default_timezone=timezone)
        return extractor.extract(text)


class AddWorkflowInputOperation:
    """"Add an input for the customer's email." One `add_input` change."""

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        change = _single_change(summary)
        return bool(change and change.get("action") == "add_input" and change.get("parameters"))

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        change = _single_change(summary)
        assert change is not None
        param = (change.get("parameters") or [{}])[0]
        return add_workflow_input(
            raw, name=param.get("name"), input_type=str(param.get("value") or "string"),
        )


class RemoveWorkflowInputOperation:
    """"Remove the customer_email input." One `remove_input` change."""

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        change = _single_change(summary)
        return bool(change and change.get("action") == "remove_input" and change.get("parameters"))

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        change = _single_change(summary)
        assert change is not None
        param = (change.get("parameters") or [{}])[0]
        return remove_workflow_input(raw, name=param.get("name"))


class RemoveStepNoDependentsOperation:
    """"Remove the log step" — only when nothing downstream reads it. A step WITH
    dependents needs a cascade/rewire decision (`CHAT_CASES.md` S7), not a fast
    path, so `applies()` is False and it falls through to the LLM agent."""

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        change = _single_change(summary)
        if not (
            workflow_json
            and summary.get("operation") == "delete"
            and change
            and change.get("action") == "remove"
            and _step_ref(change)
        ):
            return False
        # Local import: `definition` imports this package, so a module-level one
        # would close the cycle.
        from ..definition.document import load as load_document

        return not dependents(load_document(workflow_json), _step_ref(change))

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        change = _single_change(summary)
        assert change is not None
        return remove_step_by_id(raw, _step_ref(change))


class SetWorkflowInputOperation:
    """"The team group is #hr-celebrations." One `set_input` change — giving a
    DECLARED input its value, as opposed to `add_input`, which declares a new one."""

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        change = _single_change(summary)
        return bool(change and change.get("action") == "set_input" and change.get("parameters"))

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        change = _single_change(summary)
        assert change is not None
        for param in change.get("parameters") or []:
            raw = set_workflow_input_value(raw, name=param.get("name"), value=param.get("value"))
        return raw


def _fills_a_value_only(change: Any) -> bool:
    """True when this change only puts a value somewhere that already exists —
    no new step, no new input, no structural move."""
    if not isinstance(change, dict):
        return False
    params = change.get("parameters") or []
    if not params or any(not isinstance(p, dict) or p.get("ref") for p in params):
        return False
    action = change.get("action")
    if action == "set_input":
        return True
    return action == "modify" and bool(_step_ref(change))


class InstantiateTemplateOperation:
    """Setting up a curated template — the one case where there is genuinely
    nothing to author, so nothing is authored.

    The template IS the workflow: its steps are already written, ordered and wired
    by us, and its declared `inputs` are exactly the blanks it asks the user for.
    "Set up this template" is therefore: take the document as it stands, drop the
    answers into it, save.

    **This claims the operation unconditionally — a template turn never reaches the
    composer.** That is the point, not a shortcut. A composer handed a finished
    document has no decision to make and every opportunity to get one wrong, and
    when it did, it did not merely add noise: it replaced all 19 steps of a
    template with one unrelated connector it had searched up from the words "Set
    up the ... template". Falling through on anything unexpected made the blast
    radius "the user's whole workflow". Refusing to fall through makes the worst
    case "the template, saved exactly as written" — which is a perfectly good
    workflow, and the one the user asked for.

    So a change that would restructure the document is dropped here rather than
    honoured. It is not lost to the user: the save binds the session to a real
    draft, every later turn is an ordinary `edit`, and the composer is available
    from then on with the step-preservation guard watching it. "Set it up, then
    change X" costs one extra turn and cannot eat the template.
    """

    def applies(self, summary: dict[str, Any], workflow_json: dict[str, Any] | None) -> bool:
        return bool(workflow_json) and summary.get("operation") == "template"

    def apply(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        for change in summary.get("changes") or []:
            if not _fills_a_value_only(change):
                log.info(
                    "template_structural_change_ignored",
                    action=(change or {}).get("action"),
                )
                continue
            for param in change.get("parameters") or []:
                if change.get("action") == "set_input":
                    raw = set_workflow_input_value(
                        raw, name=param.get("name"), value=param.get("value"),
                    )
                else:
                    raw = set_step_param_literal(
                        raw, _step_ref(change), param.get("name"), param.get("value"),
                    )
        return raw


#: Tried in order; the first whose `applies()` returns True handles the change.
OPERATIONS: tuple[DeterministicOperation, ...] = (
    RenameStepOperation(),
    RenameWorkflowOperation(),
    SetLiteralParamOperation(),
    SetScheduleOperation(),
    AddWorkflowInputOperation(),
    RemoveWorkflowInputOperation(),
    SetWorkflowInputOperation(),
    RemoveStepNoDependentsOperation(),
    # Last: the others are single-change fast paths, this one claims a whole
    # operation, so it must not shadow them on a session that started from a
    # template and has since asked for an ordinary edit.
    InstantiateTemplateOperation(),
)


# ── Mutators: one change each, always on a copy ─────────────────────────────

def remove_step_by_id(raw: dict[str, Any], step_id: str) -> dict[str, Any]:
    """Remove the step whose id (or name substring) matches. Raises if not found, or
    if it's the last one — a workflow with no steps isn't a workflow."""
    workflow = deepcopy(raw)
    steps = _steps(workflow)
    if not steps:
        raise ValueError("workflow has no steps to remove")
    position = _resolve_step_index(steps, step_id)
    if len(steps) == 1:
        raise ValueError("cannot remove the only remaining workflow step")
    steps.pop(position)
    return workflow


def rename_step_by_id(raw: dict[str, Any], step_id: str, name: str) -> dict[str, Any]:
    """Set the targeted step's display name. The step's `id` never changes — every
    reference and pointer aims at it."""
    workflow = deepcopy(raw)
    steps = _steps(workflow)
    steps[_resolve_step_index(steps, step_id)]["name"] = name
    return workflow


def rename_workflow_name(raw: dict[str, Any], name: str) -> dict[str, Any]:
    workflow = deepcopy(raw)
    workflow["name"] = name
    return workflow


def set_step_param_literal(
    raw: dict[str, Any], step_id: str, param: str, value: Any
) -> dict[str, Any]:
    """Set `input[param]` to a LITERAL value — "change the channel to #finance".

    Literals only: wiring a value from another step's output is a reference token,
    which the authoring agent composes. Whether the literal fits the param's declared
    type is checked downstream against the catalog.
    """
    workflow = deepcopy(raw)
    steps = _steps(workflow)
    step_input = steps[_resolve_step_index(steps, step_id)].setdefault("input", {})
    if not isinstance(step_input, dict):
        raise ValueError("step input must be an object")
    step_input[param] = value
    return workflow


def set_workflow_schedule(
    raw: dict[str, Any], *, cron: str | None, timezone: str = "UTC"
) -> dict[str, Any]:
    """Set the schedule, or clear it when `cron` is falsy. Existing scheduler
    `input_json` survives. Cron syntax is validated at deploy, not here."""
    workflow = deepcopy(raw)
    if not cron:
        workflow["scheduler"] = None
        return workflow
    existing = workflow.get("scheduler")
    scheduler: dict[str, Any] = {"cron_expression": cron, "timezone": timezone or "UTC"}
    if isinstance(existing, dict) and existing.get("input_json"):
        scheduler["input_json"] = existing["input_json"]
    workflow["scheduler"] = scheduler
    return workflow


def add_workflow_input(
    raw: dict[str, Any],
    *,
    name: str,
    input_type: str = "string",
    required: bool = True,
    label: str | None = None,
    description: str | None = None,
    default: Any = None,
    kind: str | None = None,
) -> dict[str, Any]:
    """Append a workflow input. Raises on a duplicate name; the type is validated
    against `InputType` downstream.

    The optional half of the declaration is carried so a COPY of a workflow
    keeps its own labels and defaults — a copy that kept only name and type
    would ask the user for "admin_whatsapp" instead of "Admin WhatsApp".
    Absent parts are omitted rather than written as null, so a document built
    here still matches one saved by the editor.
    """
    workflow = deepcopy(raw)
    inputs = workflow.setdefault("inputs", [])
    if not isinstance(inputs, list):
        raise ValueError("workflow inputs must be a list")
    if any(isinstance(item, dict) and item.get("name") == name for item in inputs):
        raise ValueError(f"input '{name}' already exists")
    spec: dict[str, Any] = {"name": name, "type": input_type, "required": required}
    for key, value in (
        ("kind", kind),
        ("label", label),
        ("description", description),
        ("default", default),
    ):
        if value is not None:
            spec[key] = value
    inputs.append(spec)
    return workflow


def append_step(
    raw: dict[str, Any],
    *,
    capability_ref: str,
    name: str,
    step_id: str = "",
    inputs: dict[str, Any] | None = None,
    after: str | None = None,
    before: str | None = None,
) -> dict[str, Any]:
    """Insert one step, wired as given.

    Deliberately dumb: it places a step and nothing else. Whether the capability
    exists, whether its params typecheck and whether the references resolve are
    all the catalog validator's job — asking this function to know would put the
    same rule in two places and let them disagree.

    `after`/`before` name the step to sit behind/ahead of; neither given means the
    end, which is where a consumer of everything above it belongs.
    """
    workflow = deepcopy(raw)
    steps = _steps(workflow)
    chosen = _unique_step_id(steps, step_id or capability_ref.rsplit(".", 1)[-1])
    step = {
        "id": chosen,
        "name": name or chosen.replace("_", " ").title(),
        "capabilityRef": capability_ref,
        "input": dict(inputs or {}),
    }
    if after:
        steps.insert(_resolve_step_index(steps, after) + 1, step)
    elif before:
        steps.insert(_resolve_step_index(steps, before), step)
    else:
        steps.append(step)
    return workflow


def replace_step_capability(
    raw: dict[str, Any],
    step_id: str,
    *,
    capability_ref: str,
    name: str | None = None,
    inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Swap what a step DOES; the id and position never move, so every reference
    or pointer aimed at it keeps resolving.

    Params are not carried over from the old capability — a same-named field on
    an unrelated capability is not guaranteed to mean the same thing, so carrying
    it silently risks landing the right-looking value in the wrong place. The new
    `input` is exactly what the caller sends, nothing more. `output` is dropped:
    it described the OLD capability's shape and the save/validate pipeline
    re-stamps it from the new one.
    """
    workflow = deepcopy(raw)
    steps = _steps(workflow)
    step = steps[_resolve_step_index(steps, step_id)]
    step["capabilityRef"] = capability_ref
    step["input"] = dict(inputs or {})
    step.pop("output", None)
    if name is not None:
        step["name"] = name
    return workflow


def remove_step_param(raw: dict[str, Any], step_id: str, param: str) -> dict[str, Any]:
    """Delete one field from a step's input. Raises if the step or the field
    isn't there — clearing something absent means the caller's idea of the
    document has already drifted from the real one."""
    workflow = deepcopy(raw)
    steps = _steps(workflow)
    step_input = steps[_resolve_step_index(steps, step_id)].get("input")
    if not isinstance(step_input, dict) or param not in step_input:
        raise ValueError(f"param '{param}' not found")
    del step_input[param]
    return workflow


def add_trigger(
    raw: dict[str, Any],
    *,
    capability_ref: str,
    inputs: dict[str, Any] | None = None,
    replace_existing: bool = True,
    replace_all: bool = False,
) -> dict[str, Any]:
    """Append a trigger — manual/schedule/polling/webhook are all just a
    `capability_ref`, the same shape as a step (`WorkflowTrigger`).

    `replace_existing` drops any trigger already using this SAME capability_ref
    before adding the new one, so re-declaring "run on a schedule" replaces the
    old schedule instead of stacking two. A workflow may still hold triggers of
    OTHER kinds (a schedule and a webhook) side by side; only same-kind triggers
    are exclusive. `WorkflowTrigger` has no `name` field — none is stored.
    """
    workflow = deepcopy(raw)
    triggers = workflow.setdefault("triggers", [])
    if not isinstance(triggers, list):
        raise ValueError("workflow triggers must be a list")
    # `replace_all` CHANGES the trigger: the builder's trigger panel says "this
    # is what starts it now", so everything before it goes — without this,
    # switching kinds (schedule → new email) stacked both and the card kept
    # showing the old one.
    # A REPLACED trigger keeps its id. Steps reference a trigger by id
    # (`{{$.steps.<trigger id>.output…}}`), so minting a fresh derived id
    # orphaned every one of them: live, a template whose trigger was
    # `stage_moved` came back as `google_sheets_new_or_updated_row` and the
    # app would not publish ("Provide data row"). Only a single replaced
    # trigger can hand its id over — with several there is no one answer.
    dropped: list[str] = []
    if replace_all:
        dropped = [str(t["id"]) for t in triggers if isinstance(t, dict) and t.get("id")]
        triggers.clear()
    elif replace_existing:
        dropped = [
            str(t["id"])
            for t in triggers
            if isinstance(t, dict) and t.get("capabilityRef") == capability_ref and t.get("id")
        ]
        triggers[:] = [
            t
            for t in triggers
            if not (isinstance(t, dict) and t.get("capabilityRef") == capability_ref)
        ]
    chosen = (
        dropped[0] if len(dropped) == 1
        else _unique_step_id(triggers, capability_ref.rsplit(".", 1)[-1])
    )
    triggers.append(
        {"id": chosen, "capabilityRef": capability_ref, "input": dict(inputs or {})}
    )
    return workflow


def _unique_step_id(steps: list[dict[str, Any]], preferred: str) -> str:
    """A slug the document doesn't already use. Ids are referenced by other steps,
    so a silent collision would re-point live wiring at the wrong step."""
    base = re.sub(r"[^a-z0-9]+", "_", str(preferred).lower()).strip("_") or "step"
    taken = {str(s.get("id")) for s in steps if isinstance(s, dict)}
    if base not in taken:
        return base
    return next(f"{base}_{n}" for n in range(2, 1000) if f"{base}_{n}" not in taken)


def set_workflow_input_value(raw: dict[str, Any], *, name: str, value: Any) -> dict[str, Any]:
    """Give a DECLARED input its value, by writing it as that input's `default`.

    Raises when the input was never declared: a template's `inputs` are its
    contract with the user, and quietly adding one would widen that contract to
    something the steps never reference.
    """
    workflow = deepcopy(raw)
    inputs = workflow.get("inputs")
    if isinstance(inputs, list):
        for item in inputs:
            if isinstance(item, dict) and item.get("name") == name:
                item["default"] = value
                return workflow
    raise ValueError(f"input '{name}' not found")


def remove_workflow_input(raw: dict[str, Any], *, name: str) -> dict[str, Any]:
    workflow = deepcopy(raw)
    inputs = workflow.get("inputs")
    if not isinstance(inputs, list):
        raise ValueError(f"input '{name}' not found")
    kept = [i for i in inputs if not (isinstance(i, dict) and i.get("name") == name)]
    if len(kept) == len(inputs):
        raise ValueError(f"input '{name}' not found")
    workflow["inputs"] = kept
    return workflow


def _steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    steps = workflow.setdefault("steps", [])
    if not isinstance(steps, list):
        raise ValueError("workflow steps must be a list")
    return steps


def _resolve_step_index(steps: list[dict[str, Any]], step_id: str) -> int:
    """Exact id first, then a name substring — the intent agent resolves ids from the
    step list it's shown, but a user-typed target can arrive as a name."""
    needle = step_id.lower()
    for index, step in enumerate(steps):
        name = str(step.get("name") or "").lower()
        if str(step.get("id") or "").lower() == needle or needle in name:
            return index
    raise ValueError(f"step '{step_id}' was not found")
