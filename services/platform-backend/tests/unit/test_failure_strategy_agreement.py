"""The failure-strategy vocabulary must be the same in all three places.

There are three copies of this list and they are not importable from one another
(the schema imports `mapping`, so `mapping` cannot import the schema):

  * `workflow_json.FailureStrategy`  — what an author may write
  * `plan.py::_on_failure`           — what the compiler passes to the engine
  * Java `OnFailure.Strategy`        — what the engine implements

They drifted once already, and the failure was silent: the schema allowed
`retry` and `notify`, the engine knew neither, and the compiler mapped both to
`fail`. 344 steps said one thing and did another for as long as nobody looked.
This test is what makes the next drift loud.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

from repkate_backend.modules.workflow_service.definition.schemas.workflow_json import (
    FailureStrategy,
)
from repkate_backend.modules.workflow_service.mapping import plan

#: Read from the engine's source rather than restated, so the assertion cannot
#: pass against a stale copy of what Java is believed to implement.
_ENGINE_SOURCE = Path(
    "../repkate-workflow-execution-engine"
    "/src/main/java/com/repkate/execution/plan/model/OnFailure.java"
)


def _compiler_strategies() -> set[str]:
    """The literal set `_on_failure` checks membership against."""
    source = Path(plan.__file__).read_text()
    match = re.search(r"if strategy not in \{([^}]*)\}", source)
    assert match, "plan._on_failure no longer guards with a literal set"
    return set(re.findall(r'"([a-z_]+)"', match.group(1)))


def test_schema_and_compiler_agree() -> None:
    assert set(get_args(FailureStrategy)) == _compiler_strategies()


def test_engine_agrees() -> None:
    if not _ENGINE_SOURCE.is_file():
        return  # engine repo not checked out beside the backend
    body = _ENGINE_SOURCE.read_text()
    enum = re.search(r"enum Strategy \{(.*?)\}", body, re.S)
    assert enum, "OnFailure.Strategy is no longer a plain enum"
    engine = {name.lower() for name in re.findall(r"^\s*([A-Z_]+),?$", enum.group(1), re.M)}
    assert engine == set(get_args(FailureStrategy))


def test_no_template_uses_a_strategy_the_engine_cannot_run() -> None:
    """The catalogue is the thing that actually broke; check it directly."""
    import json

    allowed = set(get_args(FailureStrategy))
    offenders: list[str] = []
    for path in sorted(Path("catalog/templates").glob("tmpl_*.json")):
        for step in json.loads(path.read_text()).get("steps", []):
            strategy = (step.get("on_failure") or {}).get("strategy", "fail")
            if strategy not in allowed:
                offenders.append(f"{path.stem}:{step['id']}={strategy}")
    assert not offenders, offenders[:10]
