"""What the app author needs from outside, and nothing more.

Whoever runs it supplies these: the chat layer, a script, a test. The author
never reaches for a service, a session, or another agent on its own.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

from ..events import TurnStream

if TYPE_CHECKING:
    from ..ports import WorkflowPort


@dataclass(slots=True)
class PieceResult:
    """What building one piece came to."""

    outcome: Literal["card", "question", "saved", "declined", "refused"]
    #: The paused apply call and what its card shows (outcome "card").
    call: dict[str, Any] | None = None
    preview: dict[str, Any] | None = None
    #: Handed back to `apply` or `answer` next time (outcomes "card", "question").
    waiting: dict[str, Any] | None = None
    #: The question's items (outcome "question").
    items: list[Any] | None = None
    #: workflow_id, version_id, name (outcome "saved").
    saved: dict[str, Any] | None = None
    #: What the piece's builder said: its narration, or why it could not.
    text: str = ""
    #: The answered card: tool_call_id, status ("answered" or "declined"), operations.
    resolution: dict[str, Any] | None = None


class PieceBuilder(Protocol):
    """Builds one piece (a workflow or an assistant) from a plain brief."""

    async def propose(self, brief: str, *, stream: TurnStream) -> PieceResult:
        """Its plan as a card, one question, or a refusal. Saves nothing."""
        ...

    def apply(self, waiting: dict[str, Any], answer: dict[str, Any]) -> AsyncIterator[Any]:
        """The card's answer: saves it (or proposes again). Yields live events,
        then a `PieceResult` last."""
        ...

    def answer(self, waiting: dict[str, Any], text: str) -> AsyncIterator[Any]:
        """The person's answer to its question. Yields live events, then a
        `PieceResult` last."""
        ...


class Templates(Protocol):
    """Sets up a piece from a curated template once its card is approved."""

    def apply(self, waiting: dict[str, Any], answer: dict[str, Any]) -> AsyncIterator[Any]:
        """Yields live events, then a `PieceResult` last."""
        ...


@dataclass(slots=True)
class AppAuthorPorts:
    #: The app store: drafts, planned sections, looks, screens, attaching parts.
    apps: Any = None
    #: Curated templates and saved workflow documents.
    workflow: WorkflowPort | None = None
    #: The capability catalog, for dry runs of a template.
    catalog: Any = None
    pieces: PieceBuilder | None = None
    templates: Templates | None = None
