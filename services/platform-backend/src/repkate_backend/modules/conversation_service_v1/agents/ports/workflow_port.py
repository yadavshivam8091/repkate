"""WorkflowPort — read the current workflow, and save what the agent authored. The Workflow Authoring Agent composes the new ``workflow_json`` itself (it IS"""


from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class WorkflowPort(Protocol):
    """Contract for the workflow read/save operations the authoring tools call."""

    async def get_workflow(
        self, workflow_id: str, account_id: str, *, caller: Any,
    ) -> dict[str, Any] | None:
        """The workflow's metadata AND its full ``workflowJson`` (draft-else-active),
        or None when it doesn't exist in this account."""
        ...

    async def get_template(
        self, template_id: str, account_id: str,
    ) -> dict[str, Any] | None:
        """A curated template's ``workflowJson``, or None when it doesn't exist.

        The counterpart to ``get_workflow``: both answer "what document am I
        working on". An edit loads the user's draft, a template instantiation
        loads this — and everything downstream (validate, clarify, save) is the
        same authoring turn either way.
        """
        ...

    async def search_templates(
        self, query: str, account_id: str,
    ) -> list[dict[str, Any]]:
        """Up to a few curated templates that plausibly do what ``query``
        describes — receipts ``{template_id, name, one_line}``, never documents.
        ``[]`` when nothing matches or no template store is wired."""
        ...

    async def list_workflows(
        self,
        account_id: str,
        *,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> Any:
        """A page of the account's workflows (``Page[WorkflowListItemOut]``)."""
        ...

    async def create_draft(
        self,
        *,
        account_id: str,
        user_id: str,
        name: str,
        config: dict[str, Any],
        template_id: str | None = None,
    ) -> Any:
        """Create a brand-new workflow with ``config={"workflowJson": ...}`` as its
        draft. ``template_id`` is lineage, stamped so a later re-share or a
        frozen app spec can find its way back to the template."""
        ...

    async def update_config(
        self,
        *,
        account_id: str,
        workflow_id: str,
        config: dict[str, Any],
        status: str | None = None,
    ) -> Any | None:
        """Write ``config={"workflowJson": ...}`` to the existing workflow's draft."""
        ...

    async def validate_workflow(self, workflow_json: dict[str, Any]) -> list[str]:
        """Deterministic validation of an authored document against the account's
        eligible catalog: every capability exists, params match its schema, refs are
        type-assignable. No LLM. Returns error strings — empty when valid."""
        ...
