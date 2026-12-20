"""Settings. Plain `os.environ` and module constants — no pydantic, no imports.

`workflow.py` reads its ceilings from here, and the Temporal sandbox is explicitly
"not foolproof", so anything the workflow can reach stays stdlib-only.
"""

from __future__ import annotations

import os

#: The queue an agent run lives on. The Java engine starts `AgentRunWorkflow` here
#: as a child of the run it is already executing; this string is the contract.
TASK_QUEUE = os.environ.get("AGENT_TASK_QUEUE", "agent")

TEMPORAL_ADDRESS = os.environ.get("TEMPORAL_ADDRESS", "localhost:7233")
TEMPORAL_NAMESPACE = os.environ.get("TEMPORAL_NAMESPACE", "default")

#: Where a granted capability actually runs. We never execute one in this process —
#: see `compile.CapabilityToolset`, which cannot.
CONNECTOR_SERVICE_URL = os.environ.get("CONNECTOR_SERVICE_URL", "http://localhost:8081")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
SERVICE_TOKEN = os.environ.get("SERVICE_TOKEN") or os.environ.get("RUNTIME_API_TOKEN", "")

DEFAULT_MODEL = os.environ.get("AGENT_DEFAULT_MODEL", "anthropic:claude-sonnet-4-5")

#: A definition names a model; this decides whether it gets one. An allowlist rather
#: than a block list because the failure mode of guessing wrong is a bill.
MODEL_ALLOWLIST = tuple(
    m.strip()
    for m in os.environ.get(
        "AGENT_MODEL_ALLOWLIST",
        "anthropic:claude-sonnet-4-5,anthropic:claude-haiku-4-5,openai:gpt-4.1,openai:gpt-4.1-mini",
    ).split(",")
    if m.strip()
)

# ── ceilings ─────────────────────────────────────────────────────────────────
# Every one of these is a per-run ceiling, applied when the definition names none.

MAX_STEPS = int(os.environ.get("AGENT_MAX_STEPS", "20"))
DEADLINE_SEC = int(os.environ.get("AGENT_DEADLINE_SEC", "900"))
#: PLACEHOLDER. Nobody has decided what a run may spend, and this number is a guess
#: chosen to be obviously a guess. See the note in README.md — the value and what a
#: user is told when a run stops here are both product decisions, not engineering ones.
MAX_SPEND_USD = float(os.environ.get("AGENT_MAX_SPEND_USD", "1.00"))

#: How many turns one account may have in a model call at once, per worker process.
MAX_CONCURRENT_PER_ACCOUNT = int(os.environ.get("AGENT_MAX_CONCURRENT_PER_ACCOUNT", "4"))


def model_for(name: str | None) -> str:
    """The model to run, or a refusal. Never silently downgrades to the default."""
    if not name:
        return DEFAULT_MODEL
    if name not in MODEL_ALLOWLIST:
        raise ValueError(f"model {name!r} is not allowed; allowed: {', '.join(MODEL_ALLOWLIST)}")
    return name
