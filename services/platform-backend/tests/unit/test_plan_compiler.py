"""workflow.v1 → plan.v1. Field names are a wire contract with the Java
PlanParser, so these pin the shape as much as the semantics."""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_service.mapping.plan import build_plan

_WORKFLOW: dict[str, Any] = {
    "workflowId": "wf_1",
    "version": "1.0.0",
    "steps": [
        {
            "id": "read_gmail",
            "capabilityRef": "connector.gmail.read",
            "provider": "gmail",
            "category": "connector",
            "input": {"query": "inbox"},
            "next": "post_slack",
            "on_failure": {"strategy": "fail", "notify": False},
        },
        {
            "id": "post_slack",
            "capabilityRef": "connector.slack.send",
            "provider": "slack",
            "category": "connector",
            "input": {"channel": "C1"},
            "on_failure": {"strategy": "skip", "notify": True},
        },
    ],
}


def _plan(**kwargs: Any) -> dict[str, Any]:
    return build_plan(_WORKFLOW, connection_ids={"gmail": "conn_gmail"}, **kwargs)


def test_each_step_becomes_an_op_the_parser_can_read() -> None:
    ops = _plan()["ops"]

    assert [op["id"] for op in ops] == ["read_gmail", "post_slack"]
    # camelCase: PlanParser reads these keys verbatim.
    for op in ops:
        assert {"id", "capabilityRef", "capabilityVersion", "executor", "input"} <= op.keys()
        assert "connectionId" in op
        assert "onFailure" in op


def test_connection_id_is_resolved_per_provider() -> None:
    """The plan carries an opaque id, never a credential — only the connector
    service can redeem it, so credential ownership stays on this side."""
    ops = {op["id"]: op for op in _plan()["ops"]}

    assert ops["read_gmail"]["connectionId"] == "conn_gmail"
    # No connection for slack: None, not a guess.
    assert ops["post_slack"]["connectionId"] is None


def test_capability_version_defaults_to_1_when_unknown() -> None:
    ops = {op["id"]: op for op in _plan()["ops"]}
    assert ops["read_gmail"]["capabilityVersion"] == "1"

    versioned = _plan(capability_versions={"connector.gmail.read": "3"})
    pinned = {op["id"]: op for op in versioned["ops"]}
    assert pinned["read_gmail"]["capabilityVersion"] == "3"


def test_each_node_routes_to_the_executor_that_can_run_it() -> None:
    """The engine handles logic in-process and human as a gate; only connector
    and agent nodes leave it. Sending a conditional to the connector service is
    a network round trip to compare two numbers — and it 400s, because it is not
    a real capability there."""
    workflow = {
        "steps": [
            {"id": "call", "capabilityRef": "connector.slack.send_message"},
            {"id": "think", "capabilityRef": "agent.summarise"},
            {"id": "branch", "capabilityRef": "logic.condition.evaluate"},
            {"id": "approve", "capabilityRef": "human.approval"},
        ]
    }

    routed = {op["id"]: op["executor"] for op in build_plan(workflow, connection_ids={})["ops"]}

    assert routed == {
        "call": "connector",
        "think": "agent",
        "branch": "logic",
        "approve": "human",
    }


def test_a_timer_does_not_share_the_logic_executor() -> None:
    """`logic.timer.wait` lives in the logic namespace but is a durable sleep,
    not a comparison — sending it to ConditionOps would evaluate nonsense."""
    workflow = {"steps": [{"id": "wait", "capabilityRef": "logic.timer.wait"}]}
    assert build_plan(workflow, connection_ids={})["ops"][0]["executor"] == "timer"


def test_routing_does_not_depend_on_the_authored_category() -> None:
    """A composer-picked capability must route correctly even when the step
    carries no category — the ref's namespace is the source of truth."""
    workflow = {"steps": [{"id": "branch", "capabilityRef": "logic.condition.evaluate"}]}
    assert build_plan(workflow, connection_ids={})["ops"][0]["executor"] == "logic"


def test_skipped_steps_are_not_compiled() -> None:
    workflow = {
        "steps": [
            {"id": "a", "category": "connector", "capabilityRef": "c.a"},
            {"id": "b", "category": "connector", "capabilityRef": "c.b", "skip": True},
        ]
    }
    assert [op["id"] for op in build_plan(workflow, connection_ids={})["ops"]] == ["a"]


def test_an_unknown_failure_strategy_falls_back_to_fail() -> None:
    """The engine throws on an unrecognised strategy, which would fail the plan
    at parse time — long after publish, when a run is already in flight."""
    workflow = {
        "steps": [
            {"id": "a", "category": "connector", "capabilityRef": "c.a",
             "on_failure": {"strategy": "explode"}}
        ]
    }
    assert build_plan(workflow, connection_ids={})["ops"][0]["onFailure"]["strategy"] == "fail"


def test_the_envelope_matches_what_planparser_requires() -> None:
    """PlanParser throws on a missing schemaVersion, and reads `versionId` — not
    the document's semantic `version`. Both were wrong first time and only a
    real run caught it."""
    plan = build_plan(_WORKFLOW, connection_ids={}, version_id="wfv_9")

    assert plan["schemaVersion"] == "plan.v1"
    assert plan["versionId"] == "wfv_9"
    assert set(plan) == {
        "schemaVersion",
        "kind",
        "workflowId",
        "versionId",
        "triggers",
        "ops",
        "outputs",
        "strictTypes",
    }


def test_triggers_carry_id_and_ref_for_the_engine() -> None:
    """The engine seeds the FIRED trigger's event under `steps.<id>.output`,
    matching poll-source ref → trigger id via these bindings."""
    workflow = {
        **_WORKFLOW,
        "triggers": [
            {"id": "new_email", "capabilityRef": "connector.gmail.new_email", "input": {}},
        ],
    }
    plan = build_plan(workflow, connection_ids={})
    assert plan["triggers"] == [
        {"id": "new_email", "capabilityRef": "connector.gmail.new_email"}
    ]
    assert build_plan(_WORKFLOW, connection_ids={})["triggers"] == []


def test_strict_types_defaults_on() -> None:
    assert _plan()["strictTypes"] is True


def test_a_browser_step_runs_as_a_session_not_a_connector_call() -> None:
    """A browser step needs a signed-in browser that outlives the step.

    Routed to `connector` it would be POSTed to the connector service, which
    has no such capability — and `browser` is not in the engine's executor list
    either, so the mistake surfaces as a 400 mid-run rather than at publish.
    """
    plan = build_plan(
        {
            "steps": [
                {
                    "id": "file",
                    "capabilityRef": "browser.repkate.file_gstr1",
                    "provider": "gst_portal",
                    "input": {},
                }
            ]
        },
        connection_ids={"gst_portal": "conn_gst"},
    )

    assert plan["ops"][0]["executor"] == "session.browser"
    # The PORTAL owns the credential, not the "repkate" in the ref — otherwise
    # every browser step would share one connection.
    assert plan["ops"][0]["connectionId"] == "conn_gst"


def test_a_transform_runs_in_the_connector_service() -> None:
    plan = build_plan(
        {"steps": [{"id": "t", "capabilityRef": "transform.jsonata.apply", "input": {}}]},
        connection_ids={},
    )

    assert plan["ops"][0]["executor"] == "connector"
    # No credential: a transform touches nothing outside the payload it is given.
    assert plan["ops"][0]["connectionId"] is None


def test_published_outputs_read_the_field_the_schema_actually_defines() -> None:
    """WorkflowJson calls this `output`, singular, and forbids extra keys.

    Reading `outputs` found nothing for any schema-valid document, so every run
    published an empty result — silently, because an empty outputs map is also
    what a workflow with nothing declared looks like.
    """
    plan = build_plan(
        {
            "steps": [{"id": "s1", "capabilityRef": "connector.x.y", "input": {}}],
            "output": {"total": "{{$.steps.s1.output.amount}}"},
        },
        connection_ids={},
    )

    assert plan["outputs"] == {"total": "{{$.steps.s1.output.amount}}"}


def test_the_old_plural_spelling_is_not_accepted() -> None:
    """One spelling only. `extra="forbid"` already rejects `outputs` at the
    schema, so honouring it here would keep a dead dialect alive in the
    compiler and let an invalid document look like it worked."""
    plan = build_plan(
        {
            "steps": [{"id": "s1", "capabilityRef": "connector.x.y", "input": {}}],
            "outputs": {"total": "{{$.steps.s1.output.amount}}"},
        },
        connection_ids={},
    )

    assert plan["outputs"] == {}


# ── which runner the engine starts ───────────────────────────────────────────

_AGENT_WORKFLOW: dict[str, Any] = {
    "schemaVersion": "agent_workflow.v1",
    "workflowId": "wf_agent",
    "version": "1.0.0",
    "triggers": [
        {"id": "cron", "capabilityRef": "logic.schedule.cron",
         "input": {"cron_expression": "0 9 * * *"}},
    ],
    "agent": {
        "instructions": "Handle refund requests.",
        "tools": [{"capability_ref": "connector.gmail.send_email"}],
    },
}


def test_an_ordinary_workflow_carries_no_agent_block() -> None:
    """`kind` is what the engine reads before it walks `ops`
    (`textOrDefault(root, "kind", Plan.KIND_WORKFLOW)`). An ordinary workflow
    says so explicitly, and compiles exactly as it did before the field existed."""
    plan = _plan()

    assert plan["kind"] == "workflow"
    assert "agent" not in plan
    assert [op["id"] for op in plan["ops"]] == ["read_gmail", "post_slack"]


def test_an_agent_workflow_reaches_the_agent_runner() -> None:
    """Without `kind` on the plan every run defaulted to the workflow runner,
    which made the agent child workflow unreachable however correct it was."""
    plan = build_plan(_AGENT_WORKFLOW, connection_ids={}, version_id="wfv_1")

    assert plan["kind"] == "agent_workflow"
    assert plan["agent"]["instructions"] == "Handle refund requests."
    # No steps to compile, and the engine branches before it would walk them.
    assert plan["ops"] == []
    # Triggers still matter: the engine seeds whichever one fired.
    assert plan["triggers"] == [{"id": "cron", "capabilityRef": "logic.schedule.cron"}]
