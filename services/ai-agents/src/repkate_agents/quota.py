"""Two ceilings: what a run may spend, and how much of one account runs at once.

The spend half is a pure function so the workflow can apply it on every pass without
leaving the sandbox. The concurrency half is an in-process semaphore, held only for
the duration of one model call inside the `agent_turn` activity.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict

from . import config

#: Machine-readable stop reasons. These travel to the backend as the run's failure
#: type, so they are part of the contract and not log text.
SPEND_CAP = "agent.spend_cap_exceeded"
MAX_STEPS = "agent.max_steps_exceeded"
DEADLINE = "agent.deadline_exceeded"
NOT_GRANTED = "agent.capability_not_granted"
OUTPUT_INVALID = "agent.output_invalid"


def limits(defn: dict) -> dict:
    """The run's ceilings: whatever the definition asks for, capped by config.

    A definition may lower a ceiling and never raise one — otherwise the cap is a
    suggestion, and the point of a cap is that it is not.
    """
    asked = defn.get("limits") or {}
    return {
        "max_steps": min(int(asked.get("max_steps", config.MAX_STEPS)), config.MAX_STEPS),
        "max_spend_usd": min(
            float(asked.get("max_spend_usd", config.MAX_SPEND_USD)), config.MAX_SPEND_USD
        ),
        "deadline_sec": min(int(asked.get("deadline_sec", config.DEADLINE_SEC)), config.DEADLINE_SEC),
    }


# ponytail: per-process semaphores, so the ceiling is per worker and not per account
# across the fleet. Move to a Redis token when more than one worker container runs.
_slots: dict[str, asyncio.Semaphore] = defaultdict(
    lambda: asyncio.Semaphore(config.MAX_CONCURRENT_PER_ACCOUNT)
)


def slot(account_id: str | None) -> asyncio.Semaphore:
    return _slots[account_id or "unknown"]
