"""What section design needs from the workflow domain.

Consumer-side Protocols, satisfied structurally by adapters resolved off
``app.state`` at register(). Payloads are plain dicts so this module imports
no sibling types.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class WorkflowFactsPort(Protocol):
    """Everything a spec may legally reference, as plain data.

    The returned payload is BOTH the model's prompt material and the
    validator's legal-value sets, so the two cannot disagree. Keys:
    `archetype`, `trigger_delivers`, `required_inputs`, `all_inputs`,
    `subject_candidates`, `steps_that_could_be_stages`,
    `steps_that_wait_for_a_human`, `steps_producing_files`, `bindable_paths`.
    """

    async def facts_for(self, workflow_json: dict[str, Any]) -> dict[str, Any]: ...


@runtime_checkable
class WorkflowSourcePort(Protocol):
    """The published workflow behind a section, and the frozen app spec its
    template ships (None when it was not created from a template)."""

    async def get_live(self, workflow_id: str, account_id: str) -> Any | None: ...

    async def get_version(
        self, workflow_id: str, version_id: str, account_id: str
    ) -> Any | None: ...

    async def template_app_spec(
        self, workflow_id: str, account_id: str
    ) -> dict[str, Any] | None: ...


@runtime_checkable
class RunReadPort(Protocol):
    """One finished run's detail and step outcomes."""

    async def get_run_detail(self, *, run_id: str, account_id: str) -> Any | None: ...

    async def list_run_steps(self, *, run_id: str, account_id: str) -> list[Any] | None: ...
