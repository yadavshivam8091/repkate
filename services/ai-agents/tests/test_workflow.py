"""The determinism rule, checked rather than asserted in a comment."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from temporalio.exceptions import ApplicationError

from repkate_agents import quota
from repkate_agents.workflow import AgentRunWorkflow, _definition, _granted

ROOT = Path(__file__).resolve().parents[1]


def test_pydantic_ai_never_reaches_the_workflow_sandbox():
    """The Python SDK's sandbox is documented as "not foolproof", so this is enforced
    by what workflow.py imports, and that is what this checks."""
    proof = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; sys.path.insert(0, 'src');"
                " import repkate_agents.workflow;"
                " print('pydantic_ai' in sys.modules or 'httpx' in sys.modules)"
            ),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proof.returncode == 0, proof.stderr
    assert proof.stdout.strip() == "False"


def test_the_workflow_is_registered_under_the_name_the_java_engine_starts():
    from temporalio.workflow import _Definition

    definition = _Definition.must_from_class(AgentRunWorkflow)
    assert definition.name == "AgentRunWorkflow"
    assert "approved" in definition.signals


def test_a_capability_the_model_invented_is_refused_not_run():
    with pytest.raises(ApplicationError) as caught:
        _granted({"transform.jsonata.apply": {}}, {"capability_ref": "connector.bank.transfer"})
    assert caught.value.type == quota.NOT_GRANTED
    assert caught.value.non_retryable


def test_the_definition_comes_from_the_command_or_the_forwarded_plan():
    assert _definition({"definition": {"instructions": "x"}}) == {"instructions": "x"}
    assert _definition({"plan": '{"kind":"agent_workflow","agent":{"instructions":"y"}}'}) == {
        "instructions": "y"
    }
    with pytest.raises(ApplicationError) as caught:
        _definition({"plan": '{"kind":"workflow","ops":[]}'})
    assert caught.value.type == "agent.definition_missing"
