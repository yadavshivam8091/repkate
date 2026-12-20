"""Section Author Agent — designs one section, once.

Runs from the design worker at app-create; NEVER at render time. The model
decides salience only: what one row is called, which milestones matter, how
they read, which numbers deserve a tile. Structure — the archetype, which refs
are legal — is computed before the call and handed over as fact.

The output type IS the guardrail: `SectionAuthoring` is closed, so the model
cannot invent a component, a layout, or a size. A malformed attempt is a schema
violation and pydantic-ai retries it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent

from repkate_backend.core.logging import get_logger
from repkate_backend.shared.llm.ports import LlmModelPort

from ..contracts import (
    ActionSpec,
    Controls,
    FeedView,
    FieldSpec,
    Filter,
    FormField,
    StageRule,
    SummarySpec,
    TableView,
    Tile,
    TrackerSection,
    Transformer,
    TransformIn,
    TransformOut,
    UtilitySection,
)

log = get_logger(__name__)

_PROMPT = Path(__file__).parent / "prompts" / "author.md"

#: A row is a summary, not a payload dump.
MAX_ROW_FIELDS = 5


class SectionAuthoring(BaseModel):
    """Everything the model decides for one section — presentation and the
    workflow mapping that feeds it, authored together because they are two
    views of the same judgement."""

    model_config = ConfigDict(extra="forbid")

    entity_label: str = Field(
        min_length=1,
        max_length=40,
        description="What ONE row is, singular and plain: 'Prospect', 'Client'.",
    )
    subject: str = Field(
        description=(
            "Which candidate ref identifies a row. Copy one of "
            "subject_candidates verbatim."
        ),
    )
    title_path: str | None = Field(
        default=None,
        description="Optional ref from bindable_paths, copied verbatim, naming the row.",
    )
    stages: list[StageRule] = Field(
        default_factory=list,
        description=(
            "Milestones a user cares about, in order. `step` must come from "
            "the listed steps."
        ),
    )
    fields: dict[str, str] = Field(
        default_factory=dict,
        description="Row values worth keeping: label → ref copied verbatim from bindable_paths.",
    )
    columns: list[FieldSpec] = Field(
        default_factory=list, description="3-4 columns; always include the subject."
    )
    tiles: list[Tile] = Field(default_factory=list, description="0-3 headline numbers.")
    filters: list[Filter] = Field(
        default_factory=list, description="Filter axes that genuinely help; omit otherwise."
    )
    action_label: str = Field(
        min_length=1,
        max_length=60,
        description="The job, in the user's words: 'Add prospect'. Never 'Run workflow'.",
    )
    empty_label: str = Field(
        min_length=1, max_length=140, description="One honest sentence for the empty state."
    )
    view: Literal["table", "feed"] = Field(
        default="table",
        description=(
            "How rows read. 'feed' ONLY when a row is a message somebody sent "
            "(WhatsApp, email, a review) — then set feed_body."
        ),
    )
    feed_body: str | None = Field(
        default=None, description="For view='feed': the `fields` key holding the words."
    )
    feed_who: str | None = Field(
        default=None, description="For view='feed': the `fields` key naming the sender, if any."
    )
    feed_when: str | None = Field(
        default=None, description="For view='feed': the `fields` key with when it arrived."
    )
    feed_tag: str | None = Field(
        default=None,
        description="For view='feed': a short per-row badge — a channel, a rating.",
    )
    summary_field: str | None = Field(
        default=None,
        description=(
            "A `fields` key holding a composed digest of the whole check — a "
            "morning note, a report. Shown above the rows. Omit when none exists."
        ),
    )
    summary_label: str | None = Field(
        default=None,
        max_length=60,
        description="What to call the digest: 'This morning's note'.",
    )


class SectionAuthorAgent:
    """One structured call per section: facts in, salience out."""

    agent_name = "Section Author Agent"

    def __init__(self, model_provider: LlmModelPort, *, retries: int = 2) -> None:
        self._agent = Agent[None, SectionAuthoring](
            model_provider.get_model(),
            name=self.agent_name,
            output_type=SectionAuthoring,
            system_prompt=_PROMPT.read_text(encoding="utf-8").strip(),
            model_settings=model_provider.get_model_settings(),
            retries=retries,
        )

    async def author(
        self,
        *,
        facts: dict[str, Any],
        section_name: str,
        prior_spec: dict[str, Any] | None = None,
        planned_spec: dict[str, Any] | None = None,
        feedback: str | None = None,
    ) -> tuple[TrackerSection | UtilitySection, Transformer]:
        prompt = (
            f"Design the section named {section_name!r}.\n\nFACTS:\n"
            + json.dumps(facts, indent=2, default=str)
        )
        if planned_spec is not None:
            prompt += (
                "\n\nAGREED PLAN — the person accepted this section before the workflow "
                "was built, so it is the contract. Keep every column below by its exact "
                "`name` (reuse that name as the `fields` key) and every stage in "
                "`planned.stages` by label, and map the workflow's outputs into them — "
                "that mapping is the transformer's job. Add a column only when the "
                "workflow produces something the plan lacks. Never drop an agreed column "
                "or stage silently: keep it even if the best binding is imperfect.\n"
                + json.dumps(planned_spec, indent=2, default=str)
            )
        if prior_spec is not None:
            prompt += (
                "\n\nPRIOR DESIGN — a person already saw this section before the workflow "
                "changed. Keep labels, columns, and stages as close to this as the facts "
                "above still support; only change what they no longer justify:\n"
                + json.dumps(prior_spec, indent=2, default=str)
            )
        if feedback:
            prompt += f"\n\nYour last attempt was rejected: {feedback}\nFix exactly these problems."
        result = await self._agent.run(prompt)
        return assemble(result.output, facts=facts)


def assemble(
    authored: SectionAuthoring, *, facts: dict[str, Any]
) -> tuple[TrackerSection | UtilitySection, Transformer]:
    """Turn the model's decisions into the two stored artifacts."""
    inputs = [item for item in (facts.get("all_inputs") or []) if item.get("name")]
    action = ActionSpec(
        label=authored.action_label,
        fields=[
            FormField(
                name=str(item["name"]),
                label=str(item.get("label") or item["name"]),
            )
            for item in inputs
        ],
    )
    table = TableView(columns=authored.columns, empty_label=authored.empty_label)
    transformer = Transformer(
        out=TransformOut(
            subject=authored.subject,
            title=authored.title_path,
            stages=authored.stages,
            fields=dict(list(authored.fields.items())[:MAX_ROW_FIELDS]),
            outputs=list(facts.get("steps_producing_files") or []),
        ),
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
    if facts.get("archetype") == "tracker":
        # A feed needs its body; half a feed silently becomes a table — the
        # deterministic floor — and the validator judges whatever resulted.
        collection: TableView | FeedView = table
        if authored.view == "feed" and authored.feed_body:
            collection = FeedView(
                body=authored.feed_body,
                who=authored.feed_who,
                when=authored.feed_when,
                tag=authored.feed_tag,
                empty_label=authored.empty_label,
            )
        summary = (
            SummarySpec(field=authored.summary_field, label=authored.summary_label)
            if authored.summary_field and authored.summary_label
            else None
        )
        section: TrackerSection | UtilitySection = TrackerSection(
            entity_label=authored.entity_label,
            tiles=authored.tiles,
            summary=summary,
            controls=Controls(filters=authored.filters) if authored.filters else None,
            collection=collection,
            action=action,
        )
    else:
        section = UtilitySection(
            entity_label=authored.entity_label, form=action, history=table
        )
    return section, transformer
