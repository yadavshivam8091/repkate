"""Every agent the chat routes work to, by the name it is routed under.

`execution` has no agent: publish and run are a card the frontend acts on. The
agent author is its own agent, not a branch of the workflow author: same turn,
different grammar. The app author takes every authoring turn of an app chat.
"""

from __future__ import annotations

from .agent_author import AgentWorkflowAuthoringAgent
from .app_author import AppAuthoringAgent
from .information import InformationAgent
from .workflow_author import WorkflowAuthoringAgent

AGENTS = {
    agent.intent_type(): agent
    for agent in (
        WorkflowAuthoringAgent,
        AgentWorkflowAuthoringAgent,
        InformationAgent,
        AppAuthoringAgent,
    )
}
