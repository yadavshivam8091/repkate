"""Workflow-side app-spec support: structure in code, exposed via adapters.

The spec grammar, the agents and the validator live in `workflow_app_service`
— they are app concerns. What stays here is what only the workflow domain can
answer: what a workflow structurally offers.
"""

from .adapter import ProductAppWorkflowSource, WorkflowFactsAdapter
from .derive import (
    approval_steps,
    archetype_of,
    artifact_steps,
    bindable_fields,
    has_stable_subject,
    required_scalar_inputs,
    stage_steps,
    subject_candidates,
    trigger_fields_of,
    utility_subject_candidates,
)
from .facts import (
    BindablePath,
    EntityCandidate,
    FactsSheet,
    StepFact,
    build_facts_sheet,
    entity_candidates,
    output_paths,
)

__all__ = [
    "BindablePath",
    "EntityCandidate",
    "FactsSheet",
    "ProductAppWorkflowSource",
    "StepFact",
    "WorkflowFactsAdapter",
    "approval_steps",
    "archetype_of",
    "artifact_steps",
    "bindable_fields",
    "build_facts_sheet",
    "entity_candidates",
    "has_stable_subject",
    "output_paths",
    "required_scalar_inputs",
    "stage_steps",
    "subject_candidates",
    "utility_subject_candidates",
    "trigger_fields_of",
]
