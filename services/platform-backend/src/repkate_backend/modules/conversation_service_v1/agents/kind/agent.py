"""Kind Classifier — decides `workflow` vs `agent_workflow`, once, per session.

THE ONE PLACE THE QUESTION IS ASKED. `_resolve_kind` in `conversation_service`
answers "what is this turn authoring?" by reading a column; this is what finally
WRITES that column. Before this existed every session was `workflow` by server
default and the choice was never made at all.

Runs on the first authoring turn only — the window `_resolve_kind` describes,
before a workflow row exists to read the kind off. Never re-run: a session that
changed shape halfway would leave the authoring agent holding a document of the
other grammar.

Sees ONLY the user's first message, exactly like the eval's proxy agent in
`evals/classifier/run.py` — same model, same rule text, so that eval measures
this and not a different thing. NO TOOLS: a classifier that can search the
catalog starts designing instead of deciding.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import Agent

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.kinds import AGENT_WORKFLOW, WORKFLOW
from repkate_backend.shared.llm.ports import LlmModelPort

from ..kit import Traced

logger = get_logger(__name__)

_PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8").strip()

#: Its answer's shape: one row kind.
VERSION = "1"


class KindDecision(BaseModel):
    """The output asks the rule's own question, not for a verdict.

    `unlistable_part` comes FIRST deliberately: fields are generated in order,
    so the model must commit to naming the part of the sequence nobody could
    write down before it is allowed to say `agent`. At low reasoning effort
    that ordering is the only thinking space it gets. This is not a prose
    reason field — something reads it: the guard below turns an `agent` with
    no named part back into a `workflow`, which makes the prompt's final rule
    ("if you cannot name that part, it is a workflow") mechanical instead of
    advisory.

    The model says `agent`, never `agent_workflow`. The stored value keeps its
    name; `agent_workflow` shares a token with `workflow` and reads as a
    subtype of it, which invites "well, it IS a workflow". One map below
    translates, so no migration and no collision with the `agent` capability
    category."""

    #: The specific work that cannot be written as steps in advance, quoted or
    #: closely paraphrased from the request. Empty when every step is listable.
    unlistable_part: str = ""
    kind: Literal["workflow", "agent"]


def _decide(decision: KindDecision) -> str:
    """The rule's last line, enforced rather than trusted: `agent` without a
    named unlistable part is a `workflow`."""
    if decision.kind == "agent" and decision.unlistable_part.strip():
        return AGENT_WORKFLOW.row_kind
    return WORKFLOW.row_kind


class KindClassifier:
    """One call, one word out."""

    agent_name = "Chat Kind Classifier"

    def __init__(self, model_provider: LlmModelPort) -> None:
        self._agent = Agent[None, KindDecision](
            model_provider.get_model(),
            name=self.agent_name,
            output_type=KindDecision,
            system_prompt=_PROMPT,
            model_settings=model_provider.get_model_settings(),
            retries=2,
            capabilities=[Traced("kind", version=VERSION, prompt=_PROMPT)],
        )

    #: Votes per decision. The model is sampled at low effort and flips on the
    #: SAME sentence — live, one request came back agent, workflow, workflow
    #: across three runs, and the wrong rail then asked the user three rounds
    #: of questions it could not answer. Three concurrent votes cost a fraction
    #: of a cent and make the answer stable without a bigger prompt.
    votes = 3

    async def classify(self, message: str, *, conversation_id: str = "") -> str:
        """The row_kind this request should author, by majority. Never raises.

        `agent` needs more than half the votes that came back; a tie or a lost
        vote (model or network blip) counts toward `workflow`, for the same
        reason the prompt breaks ties that way: a workflow is inspectable, so
        being wrong toward it is the mistake the user can see and correct.
        """
        if not message.strip():
            return WORKFLOW.row_kind
        results = await asyncio.gather(
            *(
                self._agent.run(message, metadata={"trace_id": conversation_id})
                for _ in range(self.votes)
            ),
            return_exceptions=True,
        )
        cast_votes: list[str] = []
        for result in results:
            if isinstance(result, BaseException):
                logger.warning(
                    "kind_classification_failed",
                    conversation_id=conversation_id,
                    error=str(result),
                )
                continue
            cast_votes.append(_decide(result.output))
        agent_votes = cast_votes.count(AGENT_WORKFLOW.row_kind)
        kind = (
            AGENT_WORKFLOW.row_kind if cast_votes and agent_votes * 2 > len(cast_votes)
            else WORKFLOW.row_kind
        )
        logger.info(
            "kind_classified", conversation_id=conversation_id, kind=kind, votes=cast_votes,
        )
        return kind
