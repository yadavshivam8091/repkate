"""Post-provision steps: what happens once a runtime is up, before it goes live. Today that is trigger activation. It is its own class because the list will grow"""


from __future__ import annotations

from typing import Any, Protocol

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.definition.schemas import WorkflowDocument
from repkate_backend.modules.workflow_service.triggering.registry import TRIGGER_ACTIVATORS

log = get_logger(__name__)


class TriggerActivator(Protocol):
    async def activate(
        self,
        *,
        account_id: str,
        workflow_id: str,
        trigger: Any,
        workflow_json: WorkflowDocument,
    ) -> None: ...

    async def cancel_schedules_for_workflow(
        self, *, account_id: str, workflow_id: str
    ) -> None: ...


def _declared(trigger: Any) -> bool:
    """A trigger field counts as declared when it holds something.

    `scheduler` is an object-or-None; `poll_triggers` is a list that is empty
    when there are none. Both must read as "nothing to activate".
    """
    if trigger is None:
        return False
    if isinstance(trigger, (list, tuple, dict, set)):
        return bool(trigger)
    return True


class PostProvision:
    """Runs after `ensure`, before promote."""

    def __init__(self, activators: dict[str, TriggerActivator]) -> None:
        #: keyed by the `WorkflowDocument` field the trigger lives on ("scheduler", …)
        self._activators = activators

    def declares_triggers(self, workflow_json: WorkflowDocument) -> bool:
        """Whether there is anything to do — lets the caller skip the step (and its
        frame) rather than emitting a step that does nothing.

        Falsy, not `is not None`: a list-valued trigger field (poll_triggers) is
        an empty list when nothing is declared, and an empty list is not None.
        """
        return any(
            _declared(getattr(workflow_json, wf_field, None)) for wf_field in TRIGGER_ACTIVATORS
        )

    async def run(
        self, *, account_id: str, workflow_id: str, workflow_json: WorkflowDocument
    ) -> None:
        for wf_field in TRIGGER_ACTIVATORS:
            trigger = getattr(workflow_json, wf_field, None)
            activator = self._activators.get(wf_field)
            if not _declared(trigger) or activator is None:
                continue
            await activator.activate(
                account_id=account_id,
                workflow_id=workflow_id,
                trigger=trigger,
                workflow_json=workflow_json,
            )

    async def undo(self, *, account_id: str, workflow_id: str) -> None:
        """Reverse everything `run` registered. Best-effort per activator: one
        failing must not strand the others, because the caller is already on a
        failure path and stopping here would leave more behind, not less.
        """
        for wf_field, activator in self._activators.items():
            try:
                await activator.cancel_schedules_for_workflow(
                    account_id=account_id, workflow_id=workflow_id
                )
            except Exception as exc:  # noqa: BLE001 - compensation is best-effort
                log.warning(
                    "post_provision_undo_failed",
                    trigger=wf_field,
                    account_id=account_id,
                    workflow_id=workflow_id,
                    error=str(exc),
                    exception_type=type(exc).__name__,
                )
