"""Produce a section's spec and transformer — by copy when we can, by model
when we must.

Two paths, and the cheap one is the default:

* **Template** — a curated template ships a spec authored offline and reviewed
  by a human. Installing it is a COPY: instant, free, identical for every
  account, and it cannot drift or fail.
* **Custom** — an arbitrary workflow has no frozen spec, so the author agent
  designs one from the facts payload, validated before it is stored.
* **Floor** — a spec derived from the facts alone, with no model at all. Used
  when there is no agent configured (a capability-backed section never needs
  one: the schema is the whole story) and as the last resort when authoring
  will not converge.

The floor exists because the alternative is worse. A section with no spec
renders NOTHING — the registry returns null for an unknown archetype — so a
model outage or three bad attempts used to mean a blank panel where a person
expected their work. Plain labels and every column are ugly; blank is broken.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from repkate_backend.common.labels import humanise
from repkate_backend.core.logging import get_logger

from .agents.author import SectionAuthorAgent
from .apply import OCCURRENCE_REF
from .contracts import (
    ActionSpec,
    FieldSpec,
    FormField,
    TableView,
    TrackerSection,
    Transformer,
    TransformIn,
    TransformOut,
    UtilitySection,
)
from .validate import (
    MAX_COLUMNS,
    Problem,
    leaks_machine_words,
    problems_as_feedback,
    validate_section,
)

log = get_logger(__name__)

#: "repair ≤3" — enough attempts for the model to fix a reference or vocabulary
#: slip fed back as feedback; past this it is not converging, and the caller
#: (the design worker) decides whether a prior design is there to fall back to.
MAX_REPAIR_ATTEMPTS = 3


class SectionDesignError(RuntimeError):
    """Design could not produce a usable spec for this section."""


@dataclass(frozen=True)
class DesignedSection:
    section: TrackerSection | UtilitySection
    transformer: Transformer
    #: `template` (copied), `authored` (model) or `derived` (the floor) —
    #: provenance for the row, and what tells a later pass whether this spec is
    #: worth re-authoring when a model becomes available.
    source: str


class SectionDesignService:
    """The one place a section spec is produced, whichever path it comes from."""

    def __init__(self, author_agent: SectionAuthorAgent | None) -> None:
        self._author = author_agent

    def from_template(self, template_app_spec: dict[str, Any]) -> DesignedSection | None:
        """Copy a template's frozen spec. None when the template has none, so
        the caller falls through to the agent."""
        section_raw = template_app_spec.get("section")
        transformer_raw = template_app_spec.get("transformer")
        if not isinstance(section_raw, dict) or not isinstance(transformer_raw, dict):
            return None
        model = (
            TrackerSection if section_raw.get("archetype") == "tracker" else UtilitySection
        )
        try:
            section = model.model_validate(section_raw)
            transformer = Transformer.model_validate(transformer_raw)
        except Exception as exc:  # noqa: BLE001 — a bad frozen spec is a seed bug
            raise SectionDesignError(
                "This template's app layout is invalid — reseed the template."
            ) from exc
        return DesignedSection(section=section, transformer=transformer, source="template")

    def from_facts(self, *, section_name: str, facts: dict[str, Any]) -> DesignedSection:
        """A spec derived from the facts alone — no model, no template.

        Everything here is already decided by code: the archetype, which paths
        are bindable and what type each is, which inputs the form may ask for.
        What a model adds is JUDGEMENT — which three columns of twenty-four a
        person wants, and what to call them in their own words. Without one we
        take all of them, in order, with humanised labels: correct and plain
        rather than absent.

        This is the whole spec for a capability-backed section (one connector or
        agent, where the schema really is the whole story), and the last resort
        for any other.
        """
        candidates = list(facts.get("subject_candidates") or [])
        if not candidates:
            # Nothing identifies a row, so there is no honest spec to derive.
            raise SectionDesignError(
                f"Couldn't lay out {section_name!r}: nothing in it identifies a record."
            )
        subject = str(candidates[0])
        paths: dict[str, str] = dict(facts.get("bindable_paths") or {})

        # Leaf of the binding is the field name: `…output.status` → `status`.
        # Skipped when the leaf would leak a machine word into a label, since a
        # floor spec still may not show a person the word "run".
        fields: dict[str, str] = {}
        # Record-less work is keyed by the occurrence; "Id" is no label for it.
        subject_label = (
            "When it ran" if subject == OCCURRENCE_REF else _humanise(_leaf(subject)) or "Record"
        )
        columns: list[FieldSpec] = [FieldSpec(name="subject", label=subject_label, kind="subject")]
        for path, declared in paths.items():
            if len(columns) >= MAX_COLUMNS - 1:  # keep a slot for state
                break
            name = _leaf(path)
            label = _humanise(name)
            if not name or name in fields or not label or leaks_machine_words(label):
                continue
            fields[name] = path
            # `quantity` right-aligns and tabularises a number; anything else
            # takes the untyped floor rather than a guess that could be wrong.
            columns.append(
                FieldSpec(
                    name=name,
                    label=label,
                    kind="quantity" if declared in ("number", "integer") else "field",
                )
            )
        columns.append(FieldSpec(name="state", label="Status", kind="state"))

        inputs = [item for item in (facts.get("all_inputs") or []) if item.get("name")]
        action = ActionSpec(
            label=section_name[:60],
            fields=[
                FormField(name=str(item["name"]), label=str(item.get("label") or item["name"]))
                for item in inputs
            ],
        )
        table = TableView(columns=columns, empty_label="Nothing here yet.")
        transformer = Transformer(
            out=TransformOut(subject=subject, fields=fields),
            **{
                "in": TransformIn(
                    actions={
                        "add": {
                            str(item["name"]): f"{{{{$.action.{item['name']}}}}}"
                            for item in inputs
                        }
                    }
                )
            },
        )
        # "Record" not "Run": the validator bans machine words, and the
        # contract's own default `entity_label` ("Run") is one of them.
        section: TrackerSection | UtilitySection = (
            TrackerSection(entity_label="Record", collection=table, action=action)
            if facts.get("archetype") == "tracker"
            else UtilitySection(entity_label="Record", form=action, history=table)
        )
        problems = validate_section(section, transformer, facts=facts)
        if problems:
            raise SectionDesignError(
                f"Couldn't lay out {section_name!r}: {problems_as_feedback(problems)}"
            )
        log.info("section_spec_derived", section=section_name, columns=len(columns))
        return DesignedSection(section=section, transformer=transformer, source="derived")

    async def design(
        self,
        *,
        section_name: str,
        facts: dict[str, Any],
        template_app_spec: dict[str, Any] | None = None,
        prior_spec: dict[str, Any] | None = None,
        planned_spec: dict[str, Any] | None = None,
    ) -> DesignedSection:
        if template_app_spec:
            copied = self.from_template(template_app_spec)
            if copied is not None:
                # The SAME check the agent's output gets. A frozen spec is
                # written by hand months earlier against a workflow that may
                # since have changed, so it is the one most likely to reference
                # something that no longer exists.
                problems = validate_section(copied.section, copied.transformer, facts=facts)
                if problems:
                    raise SectionDesignError(
                        f"This template's app layout no longer matches its workflow: "
                        f"{problems_as_feedback(problems)}"
                    )
                log.info("section_spec_copied_from_template", section=section_name)
                return copied

        if self._author is None:
            # No model configured. A capability-backed section never needed one
            # anyway, and for the rest a plain layout beats a blank panel.
            return self.from_facts(section_name=section_name, facts=facts)

        feedback: str | None = None
        repair_problems: list[Problem] = []
        for attempt in range(1, MAX_REPAIR_ATTEMPTS + 1):
            try:
                section, transformer = await self._author.author(
                    facts=facts,
                    section_name=section_name,
                    prior_spec=prior_spec,
                    planned_spec=planned_spec,
                    feedback=feedback,
                )
            except Exception as exc:  # noqa: BLE001 — surfaced, never swallowed
                raise SectionDesignError(f"Couldn't design {section_name!r}.") from exc

            repair_problems = validate_section(section, transformer, facts=facts)
            if not repair_problems:
                log.info(
                    "section_spec_authored",
                    section=section_name,
                    archetype=facts.get("archetype"),
                    entity=section.entity_label,
                    attempt=attempt,
                )
                return DesignedSection(section=section, transformer=transformer, source="authored")

            feedback = problems_as_feedback(repair_problems)
            log.warning(
                "section_design_repair_attempt",
                section=section_name,
                attempt=attempt,
                problems=feedback,
            )

        # Three attempts and still not converging. Fall to the floor rather than
        # leaving the section blank, and record `derived` so a later pass knows
        # this one is still worth authoring properly.
        log.warning(
            "section_design_fell_to_floor",
            section=section_name,
            problems=problems_as_feedback(repair_problems),
        )
        return self.from_facts(section_name=section_name, facts=facts)


def _leaf(path: str) -> str:
    """`{{$.steps.s_run.output.status}}` → `status`."""
    cleaned = str(path).replace("{{", "").replace("}}", "").strip().rstrip(".")
    return cleaned.split(".")[-1] if cleaned else ""


#: One implementation, shared with the setup form's labels — see
#: `common.labels`. This one did not know "gstin" is an acronym, so the same
#: field read "GSTIN" on the form and "Gstin" as a column header.
_humanise = humanise
