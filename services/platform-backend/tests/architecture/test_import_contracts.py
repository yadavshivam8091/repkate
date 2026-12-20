"""Architecture guardrail — the conversation module's import rules, kept in
pyproject.toml under [tool.importlinter] (ids `conversation-*`):

    agents      run on their own: no chat module, no settings
    each agent  never imports another; the kit below them never imports one
    the chat    reaches an agent only through its adapter
    layers      api > services > chat_engine > repository > runtime > subjects > agents

A failure prints the import that broke a rule. One rule alone:

    uv run lint-imports --contract conversation-agents-independent
"""

from __future__ import annotations

from pathlib import Path

from importlinter.application.use_cases import lint_imports
from importlinter.configuration import configure

_PYPROJECT = Path(__file__).parents[2] / "pyproject.toml"

CONTRACTS = (
    "conversation-layers",
    "conversation-agents-standalone",
    "conversation-agents-independent",
    "conversation-agents-via-adapters",
)


def test_conversation_import_rules_hold() -> None:
    configure()  # what the `lint-imports` CLI does first
    assert lint_imports(
        config_filename=str(_PYPROJECT), limit_to_contracts=CONTRACTS, cache_dir=None,
    ), "an import rule broke; the report above names the import"
