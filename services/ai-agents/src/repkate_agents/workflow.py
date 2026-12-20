"""The loop, the awaits and the dispatch. Nothing else lives here, ever.

Temporal's Python sandbox is documented as "not foolproof", so the rule that keeps
an agent run replayable is a rule about this file rather than a rule about the
sandbox: no model call, no agent construction, no validation, no I/O. Activities are
named by STRING here — importing `activities` would pull Pydantic AI into the
sandbox through the back door, which is the one thing this file exists to prevent.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from . import quota

_TURN = workflow.ActivityConfig(
    start_to_close_timeout=timedelta(minutes=5),
    retry_policy=RetryPolicy(maximum_attempts=3),
)
_CAPABILITY = workflow.ActivityConfig(start_to_close_timeout=timedelta(minutes=5))
_INTERACTION = workflow.ActivityConfig(start_to_close_timeout=timedelta(seconds=30))

#: A human may take days. Same figure the Java engine uses for a gate.
APPROVAL_TIMEOUT = timedelta(days=7)


@workflow.defn(name="AgentRunWorkflow")
class AgentRunWorkflow:
    """One agent run.

    Started as a CHILD of the Java `RunWorkflow` when a plan's kind is
    `agent_workflow`, and directly on the `/v1/execute` path. It runs on its own task
    queue, so a slow model call cannot starve the connector steps of ordinary runs.
    """

    def __init__(self) -> None:
        self._approvals: dict[str, dict[str, Any]] = {}
        self._status = "starting"

    @workflow.signal
    def approved(self, decision: dict[str, Any]) -> None:
        # Signals can land before the await starts; Temporal buffers them, so
        # recording here and letting the condition re-check is race-free.
        self._approvals[decision["tool_call_id"]] = decision

    @workflow.query
    def status(self) -> str:
        return self._status

    @workflow.run
    async def run(self, command: dict[str, Any]) -> dict[str, Any]:
        defn = _definition(command)
        granted = {c["capability_ref"]: c for c in defn.get("capabilities") or []}
        limits = quota.limits(defn)
        deadline = workflow.now() + timedelta(seconds=limits["deadline_sec"])

        history: list[dict[str, Any]] | None = None
        results: dict[str, Any] | None = None
        spend = 0.0

        for step in range(limits["max_steps"]):
            self._status = f"turn {step + 1}"
            if workflow.now() >= deadline:
                raise _stop(quota.DEADLINE, f"run passed its {limits['deadline_sec']}s deadline")

            turn = await workflow.execute_activity(
                "agent_turn",
                {
                    "definition": defn,
                    "granted": list(granted.values()),
                    "history": history,
                    "results": results,
                    "inputs": command.get("inputs") or {},
                    "account_id": command.get("account_id"),
                },
                **_TURN,
            )
            history = turn["history"]
            spend += turn["cost_usd"]

            # Checked AFTER the turn that spent the money: the cap stops the next
            # call, it cannot un-make the one already paid for.
            if spend > limits["max_spend_usd"]:
                raise _stop(
                    quota.SPEND_CAP,
                    f"run spent {spend:.4f} against a cap of {limits['max_spend_usd']}",
                )

            if turn["output"] is not None:
                self._status = "completed"
                return turn["output"]

            results = {"calls": {}, "approvals": {}}
            # Approvals first: a run that is going to stop for a human should stop
            # before it spends anything else on its behalf.
            for call in turn["approvals"]:
                capability = _granted(granted, call)
                self._status = f"waiting for approval of {call['capability_ref']}"
                await workflow.execute_activity(
                    "create_interaction",
                    # `ExecutionActivities.InteractionRequest` exactly — same body the
                    # Java engine posts for a human gate, so the backend has one shape
                    # to serve and not two. `opId` is the tool call: it is what the
                    # answer comes back keyed on.
                    {
                        "runId": command["run_id"],
                        "opId": call["tool_call_id"],
                        "prompt": {
                            "capability_ref": call["capability_ref"],
                            "input": call["input"],
                        },
                    },
                    **_INTERACTION,
                )
                try:
                    await workflow.wait_condition(
                        lambda cid=call["tool_call_id"]: cid in self._approvals,
                        timeout=APPROVAL_TIMEOUT,
                    )
                except TimeoutError:
                    # Nobody answered in a week. Same shape as a denial: the model
                    # is told no rather than the run hanging forever.
                    pass
                decision = self._approvals.get(call["tool_call_id"]) or {}
                if not decision.get("approved"):
                    # Denial is an answer, not a failure: the model is told no and
                    # decides what to do next.
                    results["approvals"][call["tool_call_id"]] = False
                    continue
                results["calls"][call["tool_call_id"]] = await self._execute(capability, call)

            for call in turn["calls"]:
                capability = _granted(granted, call)
                results["calls"][call["tool_call_id"]] = await self._execute(capability, call)

        raise _stop(quota.MAX_STEPS, f"run passed {limits['max_steps']} steps without an answer")

    async def _execute(self, capability: dict[str, Any], call: dict[str, Any]) -> Any:
        self._status = f"running {call['capability_ref']}"
        return await workflow.execute_activity(
            "execute_capability",
            {
                "capability": call["capability_ref"],
                "capability_version": capability.get("capability_version", "1"),
                "connection_id": capability.get("connection_id"),
                "input": call["input"],
            },
            **_CAPABILITY,
        )


def _granted(granted: dict[str, Any], call: dict[str, Any]) -> dict[str, Any]:
    """A model can name any tool it likes. The grant, not the model, decides what runs."""
    capability = granted.get(call["capability_ref"])
    if capability is None:
        raise _stop(quota.NOT_GRANTED, f"{call['capability_ref']} is not granted to this agent")
    return capability


def _definition(command: dict[str, Any]) -> dict[str, Any]:
    """The agent to run: handed over directly on the `/v1/execute` path, or read out
    of the plan the Java parent already fetched and forwarded verbatim.

    Forwarding the whole plan rather than a parsed agent block keeps the agent half
    of plan.v1 readable on this side only, so Phase 2's shape churn stops here.
    """
    if command.get("definition"):
        return command["definition"]
    plan = command.get("plan")
    agent = (json.loads(plan) if isinstance(plan, str) else plan or {}).get("agent")
    if not agent:
        raise _stop("agent.definition_missing", "plan has no `agent` block to run")
    return agent


def _stop(reason: str, message: str) -> ApplicationError:
    """Ceilings and grants are decisions, not transient faults — retrying one would
    only spend the cap again."""
    return ApplicationError(message, type=reason, non_retryable=True)
