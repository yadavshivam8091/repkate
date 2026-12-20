"""The workflow author: turns a request into operations on a step-by-step
workflow, shown as a card to approve, then saved. Run it with
`DocumentAuthor(WorkflowAuthoringAgent(model)).run(AuthorInput(...), ports)`."""

from .agent import WorkflowAuthoringAgent

__all__ = ["WorkflowAuthoringAgent"]
