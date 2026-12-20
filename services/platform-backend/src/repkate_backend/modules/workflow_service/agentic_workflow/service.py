"""The pipeline behind `POST /agent-workflows/operations`.

Same four beats as the workflow endpoint — resolve a starting document, apply
the batch, validate, save — reusing that pipeline outright and handing it the
one thing that differs: the kind, which carries the agent grammar's applier, the
document a create starts from and the catalog facts stamped at save.
"""

from __future__ import annotations

from pydantic import Field

from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.workflow_service.catalog.service import CapabilityCatalogService
from repkate_backend.modules.workflow_service.definition.operations_service import (
    run_workflow_operations,
)
from repkate_backend.modules.workflow_service.definition.ports import WorkflowPort
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    WorkflowOperationsRequest,
    WorkflowOperationsResponse,
)
from repkate_backend.modules.workflow_service.kinds import AGENT_WORKFLOW

from .operations import AgentOperation


class AgentWorkflowOperationsRequest(WorkflowOperationsRequest):
    """The workflow envelope carrying the AGENT grammar.

    The envelope is genuinely the same question — create or edit, dry run or not,
    based on which version — so it is inherited. `operations` is the half that
    differs, and narrowing it here is what keeps a workflow operation from ever
    being accepted by this endpoint (and vice versa).
    """

    # Narrowing a base field, deliberately: the pipeline never interprets these
    # itself — it hands them to `kind.apply` — so the only thing that must agree
    # about their type is this class and that applier.
    operations: list[AgentOperation] = Field(  # type: ignore[assignment]
        default_factory=list, max_length=50
    )


async def run_agent_workflow_operations(
    body: AgentWorkflowOperationsRequest,
    *,
    caller: AuthClaims,
    workflow: WorkflowPort,
    catalog: CapabilityCatalogService,
) -> WorkflowOperationsResponse:
    """The agent endpoint's boundary: the kind is resolved HERE, once, and the
    shared pipeline is handed it."""
    return await run_workflow_operations(
        body, caller=caller, workflow=workflow, catalog=catalog, kind=AGENT_WORKFLOW,
    )
