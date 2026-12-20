"""Facts adapter — the workflow half of app-spec authoring, behind a port.

`workflow_app_service` needs to know what a workflow structurally offers, but
must not import this module (import-linter, and the two have different
lifecycles). So this adapter answers in PLAIN DICTS: no FactsSheet, no
BindablePath, nothing the consumer would have to import.

The payload it returns is simultaneously the model's prompt material and the
validator's legal-value sets — one structure, so the two can never disagree
about what a spec is allowed to reference.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.common.ids import new_id
from repkate_backend.core.logging import get_logger

from ..definition.operations_service import run_workflow_operations
from ..definition.schemas.operations import WorkflowOperationsRequest
from ..definition.template_plan import build_card, build_card_from_document
from ..kinds import WORKFLOW
from .capability_plan import setup_plan
from .derive import (
    approval_steps,
    archetype_of,
    artifact_steps,
    bindable_fields,
    required_scalar_inputs,
    stage_steps,
    trigger_fields_of,
    utility_subject_candidates,
)
from .facts import build_facts_sheet

log = get_logger(__name__)


class WorkflowFactsAdapter:
    """Builds the facts payload for one workflow version."""

    def __init__(self, catalog: Any) -> None:
        self._catalog = catalog

    async def facts_for(self, workflow_json: dict[str, Any]) -> dict[str, Any]:
        """Everything an app spec may legally reference, as plain data."""
        output_schemas, trigger_schemas = await self._schemas(workflow_json)
        facts = build_facts_sheet(workflow_json, output_schemas)
        trigger_fields = trigger_fields_of(workflow_json, trigger_schemas)
        return {
            "archetype": archetype_of(facts, trigger_fields),
            "trigger_delivers": trigger_fields,
            "required_inputs": required_scalar_inputs(facts),
            "all_inputs": [
                {
                    "name": item.get("name"),
                    "type": item.get("type"),
                    "label": item.get("label"),
                }
                for item in facts.inputs
                if item.get("name")
            ],
            "subject_candidates": utility_subject_candidates(facts, trigger_fields),
            "steps_that_could_be_stages": stage_steps(facts),
            "steps_that_wait_for_a_human": approval_steps(facts),
            "steps_producing_files": artifact_steps(facts),
            "bindable_paths": bindable_fields(facts),
        }

    async def _schemas(
        self, workflow_json: dict[str, Any]
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        """Catalog output schemas per capability — the FULL schema, not the
        shallow summary stamped on a step at save time."""
        outputs: dict[str, dict[str, Any]] = {}
        triggers: dict[str, Any] = {}
        refs = {
            str(step.get("capabilityRef") or step.get("capability_ref") or "")
            for step in workflow_json.get("steps") or []
            if isinstance(step, dict)
        }
        trigger_refs = {
            str(trigger.get("capabilityRef") or trigger.get("capability_ref") or "")
            for trigger in workflow_json.get("triggers") or []
            if isinstance(trigger, dict)
        }
        for ref in refs | trigger_refs:
            if not ref:
                continue
            entry = await self._catalog.get_action(ref)
            schema = getattr(entry, "output_schema", None) or {}
            if ref in refs:
                outputs[ref] = schema
            if ref in trigger_refs:
                triggers[ref] = schema
        return outputs, triggers


class ProductAppInstaller:
    """Copies a public app's workflows into the installing account.

    Reuses the same create-from-template path the chat's template setup calls;
    nothing about creating a workflow is reimplemented here. The copy is a
    DRAFT — the user adds credentials and publishes it through the normal
    deploy flow, and that publish is what designs the section.
    """

    def __init__(self, workflows: Any, workflow_port: Any, catalog: Any) -> None:
        self._workflows = workflows
        self._workflow_port = workflow_port
        self._catalog = catalog

    async def template_of(self, workflow_id: str, account_id: str) -> str | None:
        workflow = await self._workflows.get(workflow_id, account_id)
        return getattr(workflow, "workflow_template_id", None) if workflow else None

    async def template_card(
        self, template_id: str, *, caller: Any
    ) -> dict[str, Any] | None:
        """The same plan `GET /templates/{id}/card` serves, resolved here so the
        gallery never has to hand out a template id."""
        card = await build_card(
            template_id,
            caller=caller,
            workflow=self._workflow_port,
            catalog=self._catalog,
        )
        if card is None:
            return None
        operations, changes, missing = card
        return {
            "operations": operations,
            "changes": changes,
            "missing": [item.model_dump() for item in missing],
        }

    async def workflow_card(
        self, workflow_id: str, account_id: str, *, caller: Any
    ) -> dict[str, Any] | None:
        """The setup plan for a workflow that never came from a template.

        Reads the LIVE version, not the draft: a published app is what is
        running, and copying someone's half-finished edit is not what "install
        this app" promises.
        """
        source = await self._workflows.get(workflow_id, account_id)
        version_id = getattr(source, "active_version_id", None) if source else None
        if not version_id:
            return None
        version = await self._workflow_port.get_version(workflow_id, version_id, account_id)
        document = (version or {}).get("workflowJson") or {}
        card = await build_card_from_document(
            document, caller=caller, workflow=self._workflow_port, catalog=self._catalog
        )
        if card is None:
            return None
        operations, changes, missing = card
        return {
            "operations": operations,
            "changes": changes,
            "missing": [item.model_dump() for item in missing],
        }

    async def create_from_capability(
        self,
        *,
        capability_ref: str,
        name: str,
        caller: Any,
        values: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """A one-step workflow for a single connector or agent capability.

        An app section can be backed by one capability ("Look up a GSTIN")
        rather than a whole workflow. Nothing executes a lone capability — the
        engine runs a plan compiled from a document, credentials resolve at
        plan-compile, and an app's rows are projected from RUNS — so the
        capability is encoded as a one-step document, which is what "one
        connector with its inputs and outputs" already is.

        `values` are the fields the person filled in at setup. A filled field
        becomes the input's DEFAULT and disappears from the section's form; a
        field left out stays blank and the form asks for it every run. That
        absence is the whole "fix it or ask each time" decision — there is no
        flag for it.

        Deliberately no model call: the capability's own input schema is the
        whole story. Goes through `run_workflow_operations` like everything
        else, so there is still one writer and the mapping validator still sees
        it.
        """
        entry = await self._catalog.get_action(capability_ref)
        if entry is None:
            return {"workflow_id": None, "problems": [f"unknown capability {capability_ref!r}"]}
        operations = setup_plan(
            capability_ref=capability_ref,
            input_schema=getattr(entry, "input_schema", None),
            values=values,
            workflow_name=name,
        )
        return await self.create_from_template(
            template_id=None, name=name, caller=caller, operations=operations
        )

    async def create_from_template(
        self,
        *,
        template_id: str | None,
        name: str,
        caller: Any,
        operations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        result = await run_workflow_operations(
            WorkflowOperationsRequest(
                template_id=template_id,
                name=name,
                client_request_id=new_id("event"),
                operations=operations or [],  # type: ignore[arg-type]  # model-validated
            ),
            caller=caller,
            workflow=self._workflow_port,
            kind=WORKFLOW,
            catalog=self._catalog,
        )
        # The REASON travels with the outcome. Collapsing this to None threw
        # away problems that name the step, the field and what was wrong with
        # it — and the app service, having nothing to say, dropped the section
        # and reported success.
        if result.status == "applied":
            return {"workflow_id": result.workflow_id, "problems": []}
        return {
            "workflow_id": None,
            "problems": [
                f"{problem.field}: {problem.message}" if problem.field else problem.message
                for problem in result.problems
            ]
            or [f"the plan was {result.status}"],
        }


class ProductAppWorkflowSource:
    """The published workflow behind a section, plus the frozen app spec its
    template ships. Satisfies the consumer's `WorkflowSourcePort`."""

    def __init__(self, workflow_read: Any, templates: Any, workflows: Any) -> None:
        self._workflow_read = workflow_read
        self._templates = templates
        self._workflows = workflows

    async def get_live(self, workflow_id: str, account_id: str) -> Any | None:
        return await self._workflow_read.get_live(workflow_id, account_id)

    async def get_version(
        self, workflow_id: str, version_id: str, account_id: str
    ) -> Any | None:
        """A pinned version — the draft a section was attached with, before publish."""
        return await self._workflow_read.get_version(workflow_id, version_id, account_id)

    async def template_app_spec(
        self, workflow_id: str, account_id: str
    ) -> dict[str, Any] | None:
        """None when the workflow was not created from a template, or the
        template predates frozen specs — the caller then authors instead."""
        workflow = await self._workflows.get(workflow_id, account_id)
        template_id = getattr(workflow, "workflow_template_id", None) if workflow else None
        if not template_id:
            return None
        template = await self._templates.get_for_account(template_id, account_id)
        spec = getattr(template, "app_spec_json", None) if template else None
        return spec if isinstance(spec, dict) else None


class ProductAppPublisher:
    """Satisfies Product App's `WorkflowPublishPort`.

    Publishing a section's workflow is the platform's own deploy — the same
    readiness gate, the same promotion — so an app can never switch something on
    under rules the workflow page would have refused. The app decides WHICH
    workflows and in what order; it decides nothing about publishing itself.

    The deploy is a stream of frames; this drains it and reports the outcome,
    because an app publishes several workflows at once and has nothing to do
    with a per-step progress bar.
    """

    def __init__(self, readiness: Any, lifecycle: Any) -> None:
        self._readiness = readiness
        self._lifecycle = lifecycle

    async def outstanding(self, workflow_id: str, *, account_id: str) -> list[Any]:
        items = await self._readiness.outstanding_for_workflow(
            workflow_id, account_id=account_id
        )
        return list(items)

    async def discard(self, workflow_id: str, *, caller: Any) -> None:
        """The lifecycle service's own delete — teardown then archive. Reused
        rather than reimplemented so a workflow discarded with a draft app
        leaves exactly the state the workflows page would have left."""
        await self._lifecycle.delete(workflow_id, caller=caller)

    async def publish(self, workflow_id: str, *, caller: Any) -> str | None:
        """None when it went live; the failure detail otherwise."""
        detail: str | None = "Publishing did not finish."
        async for frame in self._lifecycle.publish(workflow_id, caller=caller):
            if frame.type == "completed":
                return None
            if frame.type == "failed":
                detail = frame.detail or "Publishing failed."
        return detail
