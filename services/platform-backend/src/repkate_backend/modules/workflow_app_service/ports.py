"""What this module needs FROM other modules.

Consumer-side Protocols, satisfied structurally by services this module never
imports. They are resolved off ``app.state`` at register() — the house pattern
for every cross-module edge. Return types stay loose on purpose so no sibling
schema class leaks in here.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

#: The one exception to "no sibling schema": the question a user answers is the
#: platform's shared vocabulary, and an app asking for a connector in different
#: words than the workflow page would be the bug this type prevents.
from repkate_backend.shared.interactions import ClarificationItem


@runtime_checkable
class WorkflowReadPort(Protocol):
    """The published workflow behind a section. `get_live` returning None IS
    the dormant signal — an unpublished workflow has no live version."""

    async def get_live(self, workflow_id: str, account_id: str) -> Any | None: ...

    async def get_draft(self, workflow_id: str, account_id: str) -> Any | None:
        """The pending draft version, or None — what a section is designed
        against before its workflow is published."""
        ...

    async def has_pending_draft(self, workflow_id: str, account_id: str) -> bool:
        """Unpublished edits are waiting on this workflow.

        Publishing an app skips whatever is already live, so that pressing it
        again after adding a part does not re-deploy healthy ones. Without this,
        "already live" also swallowed "live WITH changes waiting" — the exact
        case the app page's "Publish changes" button exists for."""
        ...


@runtime_checkable
class RunReadPort(Protocol):
    """Recent runs + the step scoreboard for a section's history."""

    async def list_runs(
        self,
        *,
        workflow_id: str,
        account_id: str,
        status: str | None,
        limit: int,
        cursor: str | None,
    ) -> list[Any]: ...

    async def list_run_steps(self, *, run_id: str, account_id: str) -> list[Any] | None: ...


@runtime_checkable
class RunTriggerPort(Protocol):
    """Starting a run from a section goes through the SAME command seam as the
    scheduler and manual triggers — this module never touches run internals."""

    async def trigger_run(
        self,
        *,
        account_id: str,
        workflow_id: str,
        input_json: dict[str, Any] | None,
        trigger_source: str,
        idempotency_key: str,
        user_id: str | None = None,
        session_id: str | None = None,
        #: No live version yet — run the draft once, as the run page's trial does.
        trial: bool = False,
    ) -> str: ...


@runtime_checkable
class WorkflowCopyPort(Protocol):
    """Copying a public app's workflows into the installing account.

    Copy, never share: each section gets its OWN draft workflow, created from
    the same template the original came from, so editing an installed app can
    never change the app it was installed from. Publishing is deliberately NOT
    here — the user does that from the setup page, through the same deploy path
    everything else uses.
    """

    async def template_of(self, workflow_id: str, account_id: str) -> str | None:
        """The template a workflow came from, if any. None is normal — nothing
        mints a template when an app is published — so it selects
        `workflow_card` over `template_card`, not "cannot be copied"."""
        ...

    async def workflow_card(
        self, workflow_id: str, account_id: str, *, caller: Any
    ) -> dict[str, Any] | None:
        """The same `{operations, changes, missing}`, built from a workflow's
        own live version instead of a template. None when it has no live
        version, or its steps no longer validate."""
        ...

    async def create_from_template(
        self,
        *,
        template_id: str | None,
        name: str,
        caller: Any,
        operations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """A draft, from a template when there is one. `operations` are the
        card's filled-in values and any steps the user dropped; with no
        template they are also what CREATES the steps, so they are never empty
        in that case.

        Returns `{"workflow_id": str | None, "problems": list[str]}`. The
        problems matter as much as the id: a rejected plan used to come back as
        a bare None, and the caller had nothing to tell the user beyond "it
        did not work" — so installing a two-part app quietly produced a
        one-part app. Sentences, not validator objects, because they cross a
        module boundary to be shown to a person."""
        ...

    async def create_from_capability(
        self,
        *,
        capability_ref: str,
        name: str,
        caller: Any,
        values: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """A draft for ONE connector or agent capability — a section that is a
        single action ("Look up a GSTIN") rather than a whole workflow.

        Encoded as a one-step workflow, because nothing executes a lone
        capability: the engine runs a plan compiled from a document, and an
        app's rows are projected from runs. The step and its inputs are derived
        from the capability's own schema, so no model is involved.

        `values` are what the person filled in at setup: a filled field becomes
        that input's default and the section's form stops asking for it, while
        anything left out is asked on every run. Same
        `{"workflow_id", "problems"}` contract as `create_from_template`.
        """
        ...

    async def template_card(
        self, template_id: str, *, caller: Any
    ) -> dict[str, Any] | None:
        """The setup plan for a template — `{operations, changes, missing}`.

        The gallery resolves this server-side rather than handing out template
        ids: a public app describes what it does, never what it is built on.
        """
        ...


@runtime_checkable
class WorkflowPublishPort(Protocol):
    """Taking a section's workflow live — the platform's deploy, not a second one.

    An app owns the ORDER (which sections, which are already live, what is still
    missing across all of them); it owns none of the publishing itself, so an app
    can never go live under rules the workflow page would have refused.
    """

    async def outstanding(
        self, workflow_id: str, *, account_id: str
    ) -> list[ClarificationItem]:
        """What still stands between this workflow and going live."""
        ...

    async def publish(self, workflow_id: str, *, caller: Any) -> str | None:
        """None when it went live; the failure detail otherwise."""
        ...

    async def discard(self, workflow_id: str, *, caller: Any) -> None:
        """Tear a workflow down and archive it — the SAME delete the workflows
        page performs, not a second one.

        Used when a draft app is thrown away: the copies it made exist only
        because of that unfinished build, so they go with it. Archiving rather
        than erasing is deliberate — a workflow may have run, and a run whose
        workflow vanished is a record nobody can explain."""
        ...


@runtime_checkable
class InteractionsPort(Protocol):
    """The work waiting on a human — the "Needs you" inbox is a VIEW of it.

    Answering through an app is the same act as answering anywhere else: the
    interaction service resumes the parked run itself, so this module owns no
    resume logic and cannot drift from the platform's behaviour.
    """

    async def list_pending(self, account_id: str) -> list[dict[str, Any]]: ...

    async def complete(
        self, interaction_id: str, account_id: str, response: dict[str, Any]
    ) -> None: ...


@runtime_checkable
class SchedulePort(Protocol):
    """Next-run time per workflow. Account-scoped listing filtered locally —
    the scheduler has no by-workflow query and this module adds none."""

    async def list_schedules(
        self, account_id: str, *, status: Any | None, limit: int, offset: int
    ) -> list[Any]: ...


@runtime_checkable
class ProfilePort(Protocol):
    """`user_service`: the caller's profile, for their timezone."""

    async def get_me(self, user_id: str) -> Any: ...


@runtime_checkable
class InterfaceCatalogPort(Protocol):
    """What the APP AUTHOR (conversation module) takes from this module,
    satisfied by `WorkflowAppService`. The author never imports `spec/grammar`:
    it gets recipes and the schema as plain dicts through these two calls."""

    def recipes_for(
        self,
        domain_hint: str | None,
        section_facts: dict[str, Any],
        *,
        leads_with: str | None = None,
        buttons: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """A composed `{sources, layout, detail}` for a section's facts
        (`grammar.facts.SectionFacts` as a dict), adjusted by the author's plain
        words (what to show first; buttons as `{label, does}`) and already passed
        through the interface validator so it can be stored as-is."""
        ...

    async def store_key_stable(self, keeps: str) -> bool:
        """Whether the store the plan named (in the person's own words) hands
        every row a key that survives rows moving — the one thing a link
        between two parts may be held on. False when it cannot be told."""
        ...

    def interface_schema(self) -> dict[str, Any]:
        """The grammar's JSON Schema — author guidance and the frontend mirror."""
        ...

    async def change_layout(
        self,
        app_id: str,
        section_name: str,
        ops: list[dict[str, Any]],
        *,
        account_id: str,
    ) -> dict[str, Any]:
        """Edit one section's screen with `move`/`add`/`remove`/`set`/`reorder`
        ops in the grammar's own terms. Validated against the section's real
        facts: `{"ok": True, "layout": [...]}` when it was written, or
        `{"ok": False, "reason": <plain words>}` when nothing was."""
        ...
