"""Authoring for AGENT workflows: the operation union, its applier, and the
endpoint that writes one.

Separate from `authoring/` because the two grammars are separate — an agent has
prose, tools and ceilings where a workflow has steps and wiring. What they share
(the envelope, the pipeline, four operations, the failure reporting) is imported
from there rather than restated.

Deliberately re-exports NOTHING: `workflow_service/kinds/agent.py` imports the
applier and the operation union from here, and a package that eagerly imports
its own service layer would make that a cycle. Import the submodule you need.
"""
