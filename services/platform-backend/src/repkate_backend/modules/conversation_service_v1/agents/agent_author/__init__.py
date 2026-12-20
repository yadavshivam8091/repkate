"""The agent author: the same turn shape as the workflow author, for an
assistant that judges each item. Run it with
`DocumentAuthor(AgentWorkflowAuthoringAgent(model)).run(AuthorInput(...), ports)`."""

from .agent import AgentWorkflowAuthoringAgent

__all__ = ["AgentWorkflowAuthoringAgent"]
