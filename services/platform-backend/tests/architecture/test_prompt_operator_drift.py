"""The prompts and the condition grammar must name the same operators.

Drift is silent in the expensive direction: add an operator to `OPERATORS` and the
model never learns it exists; name one in a prompt that the code dropped and the
model emits it confidently into a hard parse error. Neither shows up in any other
test, because no test runs the model.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from repkate_backend.modules.workflow_service.mapping.condition import OPERATORS

_AGENTS = Path("src/repkate_backend/modules/conversation_service_v1/agents")
# The intent prompt is left out deliberately: the router classifies only —
# conditions (and every other authoring concern) live in the authoring prompt.
_WITH_OPERATOR_TABLES = ("workflow_author/prompt.md",)


@pytest.mark.parametrize("filename", _WITH_OPERATOR_TABLES)
def test_prompt_names_every_operator(filename: str) -> None:
    text = (_AGENTS / filename).read_text()
    missing = sorted(name for name in OPERATORS if f"`{name}`" not in text)
    assert not missing, f"{filename} does not name: {missing}"
